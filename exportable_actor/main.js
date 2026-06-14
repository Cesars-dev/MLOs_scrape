import { Actor } from 'apify';
import { playwright } from 'apify';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

await Actor.init();

const input = await Actor.getInput();
const mode = input.mode || 'company_mlos';
const nmlsIds = input.nmlsIds || [];
const maxItems = input.maxItems || 100;
const includePhones = input.includePhones !== false;
const twocaptchaApiKey = input.twocaptchaApiKey || '';

if (!twocaptchaApiKey) {
    throw new Error('twocaptchaApiKey is required');
}

// Load the page function from file
const pageFunctionPath = path.join(__dirname, 'page_function.js');
const pageFunctionCode = fs.readFileSync(pageFunctionPath, 'utf8');

// Build the full page function string to pass to playwright-scraper
const fullPageFunction = `
async function pageFunction(context) {
    const TWOCAPTCHA_KEY = ${JSON.stringify(twocaptchaApiKey)};
    const MODE = ${JSON.stringify(mode)};
    const NMLS_IDS = ${JSON.stringify(nmlsIds)};
    const MAX_ITEMS = ${maxItems};
    const INCLUDE_PHONES = ${includePhones};
    context.input = context.input || {};
    context.input.twocaptchaApiKey = TWOCAPTCHA_KEY;
    context.input.mode = MODE;
    context.input.nmlsIds = NMLS_IDS;
    context.input.maxItems = MAX_ITEMS;
    context.input.includePhones = INCLUDE_PHONES;
    ${pageFunctionCode}
}
`;

// Start actor run via API
const proxyGroups = input.proxyConfiguration?.apifyProxyGroups || ['RESIDENTIAL'];

const payload = {
    pageFunction: fullPageFunction,
    startUrls: [{
        url: `https://www.nmlsconsumeraccess.org/EntityDetails.aspx/${mode === 'company_mlos' ? 'COMPANY' : 'INDIVIDUAL'}/${nmlsIds[0]}`
    }],
    pageFunctionInput: {
        mode: mode,
        nmlsIds: nmlsIds,
        maxItems: maxItems,
        includePhones: includePhones,
        twocaptchaApiKey: twocaptchaApiKey
    },
    proxyConfiguration: {
        useApifyProxy: true,
        apifyProxyGroups: proxyGroups
    },
    pageFunctionTimeoutSecs: 600,
    pageLoadTimeoutSecs: 120,
    maxConcurrency: 1,
    browserType: 'chromium',
    headless: true,
    waitUntil: 'domcontentloaded'
};

Actor.log.info(`Calling playwright-scraper actor...`);
Actor.log.info(`Mode: ${mode}, IDs: ${JSON.stringify(nmlsIds)}`);

// Run the playwright-scraper and wait for results
const run = await Actor.call('apify/playwright-scraper', payload, {
    memory: 2048,
    timeoutSecs: 600
});

// Get results
const datasetId = run.defaultDatasetId;
const { items } = await Actor.openDataset(datasetId).getData();

Actor.log.info(`Received ${items.length} records`);

for (const item of items) {
    if (item && !item['#error']) {
        await Actor.pushData(item);
    } else if (item && item['#error']) {
        Actor.log.warning(`Skipping error record: ${JSON.stringify(item['#debug']?.url)}`);
    }
}

Actor.log.info('Done');
await Actor.exit();