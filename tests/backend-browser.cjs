// Run against a disposable authenticated backend with an empty database.
const {chromium} = require('playwright');
const {strict: assert} = require('node:assert');
const path = require('node:path');
const fs = require('node:fs/promises');

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage();
    await page.goto(process.env.FINPILOT_TEST_URL + '/backend.html');
    await page.getByLabel('Workspace token').fill(process.env.FINPILOT_TEST_TOKEN);
    await page.getByRole('button',{name:'Sign in'}).click();
    await page.locator('#files').setInputFiles(['total-mismatch.pdf','invoice-scan.png'].map(name => path.join(__dirname,'../dist/samples',name)));
    await page.getByText('Process batch',{exact:true}).click();
    await page.waitForFunction(() => document.querySelector('#register').options.length === 2);
    const fields = JSON.parse(await page.locator('#fields').inputValue());
    assert.equal(fields.number,'DEMO-1002');
    await page.locator('#fields').fill(JSON.stringify({...fields,total:29500}));
    await page.locator('#reason').fill('Checked original amount');
    await page.getByText('Save and recheck',{exact:true}).click();
    await page.getByRole('status').getByText('Draft ready',{exact:true}).waitFor();
    await page.getByText('Submit decision',{exact:true}).click();
    await page.getByRole('status').getByText('Approved',{exact:true}).waitFor();
    for (const id of ['journal','report-csv','report-xlsx','report-json','report-pdf']) {
      const [file] = await Promise.all([page.waitForEvent('download'),page.locator('#'+id).click()]);
      assert.ok((await fs.stat(await file.path())).size > 10);
    }
    await page.reload();
    await page.getByLabel('Workspace token').fill(process.env.FINPILOT_TEST_TOKEN);
    await page.getByRole('button',{name:'Sign in'}).click();
    await page.waitForFunction(() => document.querySelector('#detail').textContent.includes('Approved'));
    console.log('PASS: batch, OCR, correction, approval, five downloads and persisted approval');
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode = 1;});
