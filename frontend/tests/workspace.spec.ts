import { expect, test } from '@playwright/test';

test('analyst can search, investigate and scan', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('textbox', { name: 'Email address' }).fill(process.env.SENTINEL_TEST_EMAIL || 'analyst@local.test');
  await page.getByLabel('Password').fill(process.env.SENTINEL_TEST_PASSWORD || '');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Priority packages' })).toBeVisible();
  if (process.env.SENTINEL_SCREENSHOT) await page.screenshot({ path: process.env.SENTINEL_SCREENSHOT, fullPage: true });
  await page.getByRole('link', { name: 'Package explorer', exact: true }).click();
  await page.getByRole('textbox', { name: 'Search packages' }).fill('quartz-parser');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByRole('link', { name: /quartz-parser/ }).click();
  await expect(page.getByRole('heading', { name: /quartz-parser/ })).toBeVisible();
  await expect(page.getByText('Data coverage', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Ask assistant' }).click();
  await page.getByRole('button', { name: 'Show vulnerability advisory evidence' }).click();
  await expect(page.getByText(/Synthetic advisory used/).first()).toBeVisible();
  await page.getByRole('link', { name: 'Package explorer', exact: true }).click();
  await page.getByRole('textbox', { name: 'Search packages' }).fill('quartz-parser');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByRole('link', { name: /quartz-parser/ }).click();
  await page.getByRole('button', { name: 'Start investigation' }).click();
  await expect(page.getByText('Validated citations and evidence timestamps')).toBeVisible({ timeout: 15000 });
  await expect(page.getByRole('heading', { name: 'Findings' })).toBeVisible();
  await page.getByLabel('Analyst notes').fill('Checked fixture provenance.');
  await page.getByRole('button', { name: 'Approve', exact: true }).click();
  await expect(page.getByText('Checked fixture provenance.')).toBeVisible();
  await page.getByRole('link', { name: 'Dependency scanner' }).click();
  await page.getByLabel('Manifest file').setInputFiles({
    name: 'package.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ dependencies: { react: '^19.0.0' } })),
  });
  await page.getByRole('button', { name: 'Run scan' }).click();
  await expect(page.getByText('Resolve an installed version to check exposure.')).toBeVisible({ timeout: 15000 });
  await page.getByLabel('Manifest file').setInputFiles({
    name: 'sample.cdx.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({
      bomFormat: 'CycloneDX', specVersion: '1.6',
      metadata: { component: { type: 'application', name: 'example', 'bom-ref': 'app' } },
      components: [{ type: 'library', name: 'react', version: '19.0.0', purl: 'pkg:npm/react@19.0.0', 'bom-ref': 'react' }],
      dependencies: [{ ref: 'app', dependsOn: ['react'] }, { ref: 'react', dependsOn: [] }],
    })),
  });
  await page.getByRole('button', { name: 'Run scan' }).click();
  await expect(page.getByRole('heading', { name: 'sample.cdx.json' })).toBeVisible();
  await page.getByRole('button', { name: 'Trace dependents' }).click({ timeout: 15000 });
  await expect(page.getByRole('list', { name: 'Dependency path from the application' })).toContainText('pkg:npm/react@19.0.0');
  await page.getByLabel('Upgrade candidate version').fill('19.0.1');
  await page.getByRole('button', { name: 'Simulate upgrade' }).click();
  await expect(page.getByText('Advisory data is unavailable for one or both versions.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'sample.cdx.json' })).toBeVisible();
  await page.getByRole('link', { name: 'Alerts', exact: true }).click();
  const acknowledge = page.getByRole('button', { name: 'Acknowledge', exact: true }).first();
  await expect(page.getByRole('heading', { name: 'Recent alerts' })).toBeVisible();
  if (await acknowledge.count()) {
    await acknowledge.click();
    await expect(page.getByText('Acknowledged', { exact: true }).first()).toBeVisible();
  }
});

test('public advisory evidence stays cited through the assistant', async ({ page }) => {
  test.skip(process.env.SENTINEL_TEST_PUBLIC !== '1', 'Requires the public minimist fixture and live local provider');
  await page.goto('/');
  await page.getByRole('textbox', { name: 'Email address' }).fill(process.env.SENTINEL_TEST_EMAIL || 'analyst@local.test');
  await page.getByLabel('Password').fill(process.env.SENTINEL_TEST_PASSWORD || '');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('link', { name: 'Package explorer', exact: true }).click();
  await page.getByRole('textbox', { name: 'Search packages' }).fill('minimist');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByRole('link', { name: 'minimist', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Current assessment' })).toBeVisible();
  await page.getByRole('button', { name: 'Advisories', exact: true }).click();
  await expect(page.getByRole('link', { name: /^(GHSA|CVE)-/ }).first()).toBeVisible();
  await page.getByRole('link', { name: 'Ask assistant' }).click();
  const delivered = page.waitForResponse(response => response.url().endsWith('/api/v1/ai/ask'));
  await page.getByRole('button', { name: 'Show vulnerability advisory evidence' }).click();
  const answer = await (await delivered).json();
  expect(answer.mode).toBe('provider');
  expect(answer.claims.length).toBeGreaterThan(0);
  for (const claim of answer.claims) {
    expect(answer.citations.some((evidence: { id: string; excerpt: string }) =>
      evidence.id === claim.evidence_id && evidence.excerpt.includes(claim.text))).toBe(true);
  }
  await expect(page.getByText('Provider', { exact: true })).toBeVisible();
  await page.goBack();
  await page.getByRole('button', { name: 'Start investigation' }).click();
  await expect(page.getByText('Validated citations and evidence timestamps')).toBeVisible({ timeout: 15000 });
  await expect(page.getByRole('link', { name: /^(GHSA|CVE)-/ }).first()).toBeVisible();
  await page.getByLabel('Analyst notes').fill('Checked citations against public advisory records.');
  await page.getByRole('button', { name: 'Approve', exact: true }).click();
  await expect(page.getByText('Checked citations against public advisory records.')).toBeVisible();
});
