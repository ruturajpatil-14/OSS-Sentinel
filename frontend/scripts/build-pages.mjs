import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';

const origin = new URL(process.env.VITE_API_ORIGIN || '');
if (origin.protocol !== 'https:' || origin.origin !== process.env.VITE_API_ORIGIN) {
  throw new Error('VITE_API_ORIGIN must be an HTTPS origin without a trailing slash');
}

execFileSync('npm', ['run', 'build'], {
  stdio: 'inherit',
  env: { ...process.env, VITE_ALLOW_REGISTRATION: 'false' },
});

const policy = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "font-src 'self'",
  "img-src 'self' data:",
  `connect-src ${origin.origin}`,
  "base-uri 'none'",
  "frame-ancestors 'none'",
  "form-action 'self'",
].join('; ');
writeFileSync('dist/_headers', [
  '/*',
  `  Content-Security-Policy: ${policy}`,
  '  Referrer-Policy: no-referrer',
  '  X-Content-Type-Options: nosniff',
  '  Permissions-Policy: camera=(), microphone=(), geolocation=()',
  '',
].join('\n'));
