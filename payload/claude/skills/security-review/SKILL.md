---
name: security-review
description: Use this skill when adding authentication, handling user input, working with secrets, creating endpoints or routes, uploading or serving files, or implementing payment/sensitive features. Provides a comprehensive security checklist and concrete code patterns. Make sure to reach for this skill whenever a change touches user input, database queries, sessions, file handling, or anything that reads or writes sensitive data — even if the user doesn't explicitly say "security".
metadata:
  origin: ECC
---

# Security Review Skill

This skill ensures all code follows security best practices and identifies potential vulnerabilities. The examples below are illustrative — apply the underlying principle even when the framework or helper differs from what's shown.

## When to Activate

- Implementing authentication or authorization
- Handling user input or file uploads
- Creating new endpoints, routes, or controllers
- Working with secrets or credentials
- Implementing payment features
- Storing or transmitting sensitive data
- Integrating third-party APIs

## Security Checklist

### 1. Secrets Management

#### FAIL: NEVER Do This
```php
$apiKey     = 'sk-proj-xxxxx';   // Hardcoded secret
$dbPassword = 'password123';     // In source code
```

#### PASS: ALWAYS Do This
```php
$apiKey = getenv('OPENAI_API_KEY');
$dbUrl  = getenv('DATABASE_URL');

// Verify secrets exist
if ($apiKey === false || $apiKey === '') {
    throw new RuntimeException('OPENAI_API_KEY not configured');
}
```

```php
// Laravel: read secrets through config(), which pulls from .env.
// Call env() ONLY inside config files — once the config is cached,
// env() returns null at runtime and your code silently breaks.
$apiKey = config('services.openai.key');
```

```php
// WordPress: define secrets in wp-config.php (ideally outside the
// web root) or load them from the server environment.
if (! defined('OPENAI_API_KEY')) {
    wp_die('OPENAI_API_KEY not configured');
}
```

#### Verification Steps
- [ ] No hardcoded API keys, tokens, or passwords
- [ ] All secrets in environment variables / `.env` / `wp-config.php`
- [ ] `.env` (and any local secret file) in `.gitignore`
- [ ] `wp-config.php` not committed and not web-accessible
- [ ] No secrets in git history
- [ ] Production secrets in the server environment or a host secret store

### 2. Input Validation

#### Always Validate User Input
```php
// Laravel: validate before touching the model layer.
$validated = $request->validate([
    'email' => ['required', 'email'],
    'name'  => ['required', 'string', 'max:100'],
    'age'   => ['required', 'integer', 'min:0', 'max:150'],
]);

User::create($validated);
// For reusable rules, move this into a Form Request class.
```

```php
// WordPress: sanitize on input, escape on output.
$email = sanitize_email( wp_unslash( $_POST['email'] ?? '' ) );
$name  = sanitize_text_field( wp_unslash( $_POST['name'] ?? '' ) );
$age   = absint( $_POST['age'] ?? 0 );

if ( ! is_email( $email ) ) {
    wp_die( 'Invalid email' );
}
```

#### File Upload Validation
```php
function validate_file_upload(array $file): bool
{
    // 1. Trust PHP's own upload check, not the path in the request.
    if (! is_uploaded_file($file['tmp_name'])) {
        throw new RuntimeException('Invalid upload');
    }

    // 2. Size check (5MB max)
    $maxSize = 5 * 1024 * 1024;
    if ($file['size'] > $maxSize) {
        throw new RuntimeException('File too large (max 5MB)');
    }

    // 3. Detect the REAL MIME type from the file contents.
    //    Never trust $file['type'] — the client sends it and can lie.
    $finfo = finfo_open(FILEINFO_MIME_TYPE);
    $mime  = finfo_file($finfo, $file['tmp_name']);
    finfo_close($finfo);

    $allowedTypes = ['image/jpeg', 'image/png', 'image/gif'];
    if (! in_array($mime, $allowedTypes, true)) {
        throw new RuntimeException('Invalid file type');
    }

    // 4. Extension check against a whitelist.
    $allowedExt = ['jpg', 'jpeg', 'png', 'gif'];
    $ext = strtolower(pathinfo($file['name'], PATHINFO_EXTENSION));
    if (! in_array($ext, $allowedExt, true)) {
        throw new RuntimeException('Invalid file extension');
    }

    return true;
}
```

#### Verification Steps
- [ ] All user inputs validated with rules/schemas
- [ ] File uploads restricted (size, real MIME type, extension)
- [ ] No direct use of user input in queries
- [ ] Whitelist validation (not blacklist)
- [ ] Error messages don't leak sensitive info
- [ ] Uploaded files stored safely (see section 9)

### 3. SQL Injection Prevention

#### FAIL: NEVER Concatenate SQL
```php
// DANGEROUS — SQL injection vulnerability
$sql = "SELECT * FROM users WHERE email = '$userEmail'";
$db->query($sql);
```

#### PASS: ALWAYS Use Parameterized Queries
```php
// Safe — PDO prepared statement
$stmt = $pdo->prepare('SELECT * FROM users WHERE email = ?');
$stmt->execute([$userEmail]);
$user = $stmt->fetch();
```

```php
// Laravel: the query builder / Eloquent bind values automatically.
$user = User::where('email', $userEmail)->first();

// Even raw queries take bindings — never interpolate:
$rows = DB::select('SELECT * FROM users WHERE email = ?', [$userEmail]);
```

```php
// WordPress: ALWAYS run dynamic values through $wpdb->prepare().
$user = $wpdb->get_row(
    $wpdb->prepare(
        "SELECT * FROM {$wpdb->users} WHERE user_email = %s",
        $userEmail
    )
);
```

#### Verification Steps
- [ ] All database queries use parameterized/prepared statements
- [ ] No string concatenation in SQL
- [ ] ORM/query builder used correctly
- [ ] Every `$wpdb` call with a dynamic value uses `prepare()`

### 4. Authentication & Authorization

#### Session & Cookie Handling
```php
// WRONG: exposing the session id to JavaScript makes XSS far worse
// (e.g. echoing it into a <script> var, or HttpOnly disabled).

// CORRECT: harden the session cookie BEFORE session_start().
session_set_cookie_params([
    'httponly' => true,
    'secure'   => true,       // HTTPS only
    'samesite' => 'Strict',
    'lifetime' => 3600,
]);
session_start();

// Regenerate the id on login to prevent session fixation.
session_regenerate_id(true);
```

#### Authorization Checks
```php
// Generic: verify authorization FIRST, then do the sensitive operation.
function delete_user(int $userId, User $requester): void
{
    if ($requester->role !== 'admin') {
        http_response_code(403);
        exit('Unauthorized');
    }

    // Proceed with deletion
}
```

```php
// Laravel: centralize the rules in Policies / Gates.
$this->authorize('delete', $user);        // throws 403 automatically
// or: if (Gate::denies('delete', $user)) { abort(403); }
```

```php
// WordPress: check the capability, not just that someone is logged in.
if ( ! current_user_can( 'delete_users' ) ) {
    wp_die( 'Unauthorized', 403 );
}
```

#### Scope Every Query to Its Owner
```php
// Don't rely on the UI hiding data — enforce ownership in the query.
// Never accept an id from the request and trust it belongs to the caller.

// Laravel:
$posts = Post::where('user_id', auth()->id())->get();

// Generic: always constrain the query to the authenticated user,
// even for a "get by id" lookup.
```

#### Verification Steps
- [ ] Session cookies flagged HttpOnly + Secure + SameSite=Strict
- [ ] Session id regenerated on login (fixation prevention)
- [ ] Authorization checks before sensitive operations
- [ ] Capability/policy checks (not just "is logged in")
- [ ] Role-based access control implemented
- [ ] Queries scoped to the resource owner

### 5. XSS Prevention

#### Escape On Output
```php
// Generic PHP: escape everything you print into HTML.
echo htmlspecialchars($userInput, ENT_QUOTES | ENT_HTML5, 'UTF-8');
```

```php
{{-- Laravel Blade escapes automatically --}}
{{ $userInput }}

{{-- {!! $raw !!} does NOT escape. Only use it for content you have
     ALREADY sanitized (see the whitelist below). --}}
```

```php
// WordPress: match the escaping function to the context.
echo esc_html( $text );        // between tags
echo esc_attr( $value );       // inside an attribute
echo esc_url( $link );         // href / src
echo wp_kses_post( $rich );    // allow a safe subset of HTML
```

#### Allowing Limited HTML
```php
// When users legitimately need some HTML, allow a whitelist —
// never print raw user HTML.

// WordPress:
$clean = wp_kses( $html, [
    'p'      => [],
    'strong' => [],
    'em'     => [],
    'b'      => [],
    'i'      => [],
] );

// Framework-agnostic: use the HTMLPurifier library for the same job.
```

#### Content Security Policy

Start strict and loosen only with a documented removal plan. Do not default to
`'unsafe-inline'` or `'unsafe-eval'`; they neutralize much of CSP's protection
and should be treated as temporary compatibility debt.

```php
$csp = implode('; ', [
    "default-src 'self'",
    "base-uri 'self'",
    "object-src 'none'",
    "frame-ancestors 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: https:",
    "font-src 'self'",
    "connect-src 'self' https://api.example.com",
]);

header("Content-Security-Policy: $csp");

// Laravel: set this in a middleware's response headers.
// WordPress: hook into 'send_headers' and call header() there.
```

#### Verification Steps
- [ ] All user content escaped on output (context-appropriate)
- [ ] No raw user HTML rendered without a whitelist
- [ ] CSP headers configured
- [ ] Blade `{!! !!}` / raw echo only on already-sanitized content

### 6. CSRF Protection

#### Tokens / Nonces
```php
{{-- Laravel: drop @csrf into every form; the VerifyCsrfToken
     middleware checks it on all POST/PUT/PATCH/DELETE routes. --}}
<form method="POST" action="/profile">
    @csrf
    <!-- ... -->
</form>
```

```php
// WordPress uses nonces for the same purpose.

// In the form:
wp_nonce_field( 'update_profile', 'profile_nonce' );

// When handling the request:
if ( ! isset( $_POST['profile_nonce'] )
     || ! wp_verify_nonce( $_POST['profile_nonce'], 'update_profile' ) ) {
    wp_die( 'Invalid nonce', 403 );
}

// For admin-post / AJAX handlers:
check_admin_referer( 'update_profile', 'profile_nonce' );
// check_ajax_referer( 'update_profile', 'profile_nonce' );
```

```php
// Generic pattern: issue a per-session token, embed it in the form,
// and compare with hash_equals() (constant-time) on submit.
if (! hash_equals($_SESSION['csrf'] ?? '', $_POST['csrf'] ?? '')) {
    http_response_code(403);
    exit('Invalid CSRF token');
}
```

#### SameSite Cookies
```php
setcookie('session', $sessionId, [
    'httponly' => true,
    'secure'   => true,
    'samesite' => 'Strict',
]);
```

#### Verification Steps
- [ ] CSRF token / nonce on every state-changing operation
- [ ] Token comparison is constant-time (`hash_equals`)
- [ ] SameSite=Strict on all cookies

### 7. Rate Limiting

#### Endpoint Rate Limiting
```php
// Laravel: throttle middleware — 60 requests/minute per user or IP.
Route::middleware('throttle:60,1')->group(function () {
    Route::post('/api/thing', /* ... */);
});
```

#### Expensive & Auth Operations
```php
// Tighter limits protect login and other costly routes. Rate limiting
// login is one of the cheapest defenses against brute-force / credential
// stuffing — do not skip it.
Route::middleware('throttle:5,1')->post('/login', /* ... */);
```

```php
// WordPress / generic: a simple counter in a transient (or object cache).
$key   = 'rl_' . md5( $_SERVER['REMOTE_ADDR'] );
$count = (int) get_transient( $key );

if ( $count >= 10 ) {
    wp_die( 'Too many requests', 429 );
}
set_transient( $key, $count + 1, MINUTE_IN_SECONDS );
```

#### Verification Steps
- [ ] Rate limiting on all public endpoints
- [ ] Stricter limits on login and expensive operations
- [ ] IP-based rate limiting
- [ ] User-based rate limiting (authenticated)

### 8. Sensitive Data Exposure

#### Logging
```php
// WRONG: writing credentials to the log
error_log('User login: ' . print_r(['email' => $email, 'password' => $password], true));

// CORRECT: log identifiers, never secrets
error_log('User login: ' . $userId);
// Laravel: Log::info('User login', ['user_id' => $userId]);
```

#### Error Messages
```php
// WRONG: leaking internals (stack traces, SQL errors, debug pages).

// CORRECT: generic message to the user, detail to the server log.
try {
    // ...
} catch (Throwable $e) {
    error_log('Internal error: ' . $e->getMessage());
    http_response_code(500);
    exit('An error occurred. Please try again.');
}
```

```php
// Turn debug OFF in production:
// - php.ini:      display_errors = Off, log_errors = On
// - Laravel .env: APP_DEBUG=false, APP_ENV=production
// - WordPress:    WP_DEBUG=false, WP_DEBUG_DISPLAY=false
```

#### Verification Steps
- [ ] No passwords, tokens, or secrets in logs
- [ ] Error messages generic for users
- [ ] Detailed errors only in server logs
- [ ] Debug mode disabled in production; no stack traces exposed

### 9. File, Path & Command Security

#### FAIL: Path Traversal & File Inclusion
```php
// DANGEROUS — path traversal and local file inclusion
$page = $_GET['page'];
include $page . '.php';       // ?page=../../some/other/file
readfile($_GET['file']);      // arbitrary file read
```

#### PASS: Whitelist & Confine Paths
```php
// Whitelist what can be loaded — never trust the raw path.
$pages = ['home', 'about', 'contact'];
$page  = $_GET['page'] ?? 'home';

if (! in_array($page, $pages, true)) {
    http_response_code(404);
    exit('Not found');
}
include __DIR__ . "/pages/{$page}.php";

// For downloads, resolve the real path and confirm it stays inside
// the allowed directory.
$base = realpath(__DIR__ . '/downloads');
$path = realpath($base . '/' . basename($_GET['file'] ?? ''));

if ($path === false || ! str_starts_with($path, $base)) {
    http_response_code(403);
    exit('Forbidden');
}
readfile($path);
```

#### Uploaded File Execution
```php
// Store uploads OUTSIDE the web root, or block execution in that folder.
// If an attacker can upload shell.php AND reach it over HTTP, that's RCE.

// Randomize the stored name and keep only the validated extension:
$name = bin2hex(random_bytes(16)) . '.' . $ext;

// If uploads must live under the web root, deny execution (Apache):
//   <FilesMatch "\.(php|phtml|phar)$">
//       Require all denied
//   </FilesMatch>
```

#### Command Injection
```php
// DANGEROUS — user input reaches the shell
shell_exec("convert {$_GET['file']} out.png");

// Safe — escape every argument, or avoid the shell entirely.
$in = escapeshellarg($userFile);
shell_exec("convert {$in} out.png");
```

#### Verification Steps
- [ ] File paths validated against a whitelist or confined with `realpath()`
- [ ] No user input passed to `include`/`require`/`readfile` unchecked
- [ ] Uploads stored outside the web root, or execution disabled there
- [ ] Stored filenames randomized; original extension re-validated
- [ ] No unescaped user input in shell commands (`escapeshellarg`)

### 10. Dependency Security

#### Regular Updates
```bash
# Check installed packages for known vulnerabilities
composer audit

# Update within your version constraints
composer update

# See what's outdated
composer outdated
```

```bash
# WordPress: keep core, plugins, and themes patched, and remove
# anything unused — abandoned plugins are a common entry point.
wp core update
wp plugin update --all
wp theme update --all
```

#### Lock Files
```bash
# ALWAYS commit the lock file
git add composer.lock

# Use the lock file for reproducible installs (CI/CD, production)
composer install   # not "composer update"
```

If the project has a JavaScript build step, `npm audit` and `npm ci` apply the same way.

#### Verification Steps
- [ ] Dependencies up to date
- [ ] No known vulnerabilities (`composer audit` clean)
- [ ] Lock files committed
- [ ] Automated dependency alerts enabled (e.g. Dependabot)
- [ ] WordPress core/plugins/themes patched, unused ones removed

## Security Testing

### Automated Security Tests
```php
// Laravel feature tests (PHPUnit / Pest)

public function test_requires_authentication(): void
{
    $this->getJson('/api/protected')->assertStatus(401);
}

public function test_requires_admin_role(): void
{
    $this->actingAs($this->normalUser)
         ->getJson('/api/admin')
         ->assertStatus(403);
}

public function test_rejects_invalid_input(): void
{
    // Laravel returns 422 for validation errors (not 400).
    $this->postJson('/api/users', ['email' => 'not-an-email'])
         ->assertStatus(422);
}

public function test_enforces_rate_limits(): void
{
    $response = null;
    foreach (range(1, 101) as $i) {
        $response = $this->getJson('/api/endpoint');
    }
    $response->assertStatus(429);
}
```

## Pre-Deployment Security Checklist

Before ANY production deployment:

- [ ] **Secrets**: No hardcoded secrets, all in `.env` / `wp-config.php` / server env
- [ ] **Input Validation**: All user inputs validated
- [ ] **SQL Injection**: All queries parameterized / `$wpdb->prepare`
- [ ] **XSS**: User content escaped on output
- [ ] **CSRF**: Token/nonce protection enabled
- [ ] **Authentication**: Session cookies hardened, id regenerated on login
- [ ] **Authorization**: Capability/policy checks in place
- [ ] **Rate Limiting**: Enabled on all endpoints, stricter on auth
- [ ] **HTTPS**: Enforced in production
- [ ] **Security Headers**: CSP, X-Frame-Options configured
- [ ] **Error Handling**: Debug off (`APP_DEBUG`/`WP_DEBUG`/`display_errors`), no stack traces
- [ ] **Logging**: No sensitive data logged
- [ ] **Dependencies**: `composer audit` clean, core/plugins patched
- [ ] **File & Path**: Uploads outside web root or execution disabled; traversal guarded
- [ ] **CORS**: Properly configured
- [ ] **Access Control**: Queries scoped to the resource owner

## Resources

- [OWASP Top 10](https://owasp.org/www-project-top-ten/)
- [Laravel Authorization](https://laravel.com/docs/authorization)
- [WordPress Security APIs](https://developer.wordpress.org/apis/security/)
- [PHP Security](https://www.php.net/manual/en/security.php)
- [Web Security Academy](https://portswigger.net/web-security)

---

**Remember**: Security is not optional. One vulnerability can compromise the entire platform. When in doubt, err on the side of caution.
