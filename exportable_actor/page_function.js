async function pageFunction(context) {
    const { page, request, log, input } = context;
    const TWOCAPTCHA_KEY = input.twocaptchaApiKey || '';
    const mode = input.mode || 'individual';
    const ids = input.nmlsIds || [request.url.match(/\d{4,}/)?.[0]].filter(Boolean);
    const maxItems = input.maxItems || 500;
    const allResults = [];

    async function solveCaptcha(page) {
        if (!page.url().includes('TuringTest')) return;
        log.info('Solving BotDetect CAPTCHA...');

        await page.locator('#ctl00_MainContent_cbxAgreeToTerms').check().catch(function() {});
        await page.waitForTimeout(1000);

        var imgEl = page.locator('img[alt="CAPTCHA"]');
        if (!(await imgEl.isVisible())) throw new Error('CAPTCHA image not found');

        // Get image data via canvas (avoids screenshot issues)
        var b64 = await page.evaluate(function() {
            var img = document.querySelector('img[alt="CAPTCHA"]');
            if (!img || img.naturalWidth === 0) return null;
            var c = document.createElement('canvas');
            c.width = img.naturalWidth;
            c.height = img.naturalHeight;
            var ctx = c.getContext('2d');
            ctx.drawImage(img, 0, 0);
            return c.toDataURL('image/png').split(',')[1];
        });
        if (!b64) throw new Error('Could not get CAPTCHA image data');
        log.info('CAPTCHA image data (' + b64.length + ' chars base64)');

        var createResp = await fetch('https://api.2captcha.com/createTask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ clientKey: TWOCAPTCHA_KEY, task: { type: 'ImageToTextTask', body: b64, case: true } })
        });
        var createData = await createResp.json();
        if (createData.errorId !== 0) throw new Error('2Captcha: ' + (createData.errorDescription || 'unknown'));
        var taskId = createData.taskId;
        log.info('2Captcha task: ' + taskId);

        var solution = null;
        for (var i = 0; i < 60; i++) {
            await new Promise(function(r) { setTimeout(r, 5000); });
            var pollResp = await fetch('https://api.2captcha.com/getTaskResult', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ clientKey: TWOCAPTCHA_KEY, taskId: taskId })
            });
            var pollData = await pollResp.json();
            if (pollData.status === 'ready') { solution = pollData.solution.text; break; }
        }
        if (!solution) throw new Error('CAPTCHA timed out');
        log.info('CAPTCHA solved: ' + solution);

        await page.locator('#ctl00_MainContent_txtTuringText').fill(solution);
        await page.waitForTimeout(500);
        var btn = page.locator('#ctl00_MainContent_btnContinue');
        if (await btn.isVisible()) await btn.click();
        else await page.evaluate(function() { document.forms[0]?.submit(); });
        await page.waitForTimeout(5000);
        log.info('Post-CAPTCHA URL: ' + page.url());
    }

    async function getSponsoredMlos(page, companyId) {
        await page.goto('https://www.nmlsconsumeraccess.org/EntityDetails.aspx/COMPANY/' + companyId,
            { waitUntil: 'domcontentloaded', timeout: 60000 });
        await page.waitForTimeout(3000);
        await solveCaptcha(page);
        await page.waitForTimeout(2000);
        var allMlos = [];
        var seen = {};
        for (var pg = 0; pg < 50; pg++) {
            var pageMlos = await page.evaluate(function() {
                var r = [];
                for (var t = 0; t < document.querySelectorAll('table').length; t++) {
                    var rows = document.querySelectorAll('table')[t].querySelectorAll('tr');
                    for (var i = 0; i < rows.length; i++) {
                        var cells = rows[i].querySelectorAll('td');
                        if (cells.length >= 2) {
                            var name = cells[0].textContent.trim();
                            var m = cells[1].textContent.match(/\d{4,}/);
                            if (name && m && name.length > 2) r.push({ name: name, nmls_id: m[0] });
                        }
                    }
                }
                return r;
            });
            for (var j = 0; j < pageMlos.length; j++) {
                if (!seen[pageMlos[j].nmls_id]) { seen[pageMlos[j].nmls_id] = true; allMlos.push(pageMlos[j]); }
            }
            log.info('Page ' + (pg+1) + ': total unique MLOs=' + allMlos.length);
            var nextBtn = page.locator('a:has-text("Next"), a.next, a[aria-label="Next"], a:has-text(">")').first();
            if (await nextBtn.isVisible().catch(function() { return false; })) {
                await nextBtn.click();
                await page.waitForTimeout(3000);
            } else break;
        }
        return allMlos;
    }

    async function scrapeMlo(page, nmlsId) {
        await page.goto('https://www.nmlsconsumeraccess.org/EntityDetails.aspx/INDIVIDUAL/' + nmlsId,
            { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(function() {});
        await page.waitForTimeout(3000);
        await solveCaptcha(page);
        await page.waitForTimeout(5000);
        var text = await page.textContent('body') || '';
        log.info('Page text length: ' + text.length + ' | URL: ' + page.url() + ' | Title: ' + (await page.title()));
        if (text.length < 50) {
            // Page might be loading via JS, wait more
            await page.waitForTimeout(5000);
            text = await page.textContent('body') || '';
            log.info('Retry text length: ' + text.length);
        }
        var result = { nmls_id: nmlsId, source_url: page.url() };
        var nameMatch = text.match(/(?:Legal Name|Name)\s*:?\s*([^\n\r]+)/i);
        if (nameMatch) result.legal_name = nameMatch[1].trim();
        var phones = [];
        var phoneMatches = text.matchAll(/\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}/g);
        for (var pm of phoneMatches) { if (phones.indexOf(pm[0]) < 0) phones.push(pm[0]); }
        if (phones.length > 0) result.phone = phones[0];
        if (phones.length > 1) result.phone_mobile = phones[1];
        var emailMatch = text.match(/[\w.+-]+@[\w-]+\.\w+/);
        if (emailMatch) result.email = emailMatch[0];
        var sponsorMatch = text.match(/Sponsor(?:ing)?\s*:?\s*([^\n\r]+(?:Inc|LLC|Corp|Company)[^\n\r]*)/i);
        if (sponsorMatch) result.sponsor = sponsorMatch[1].trim();
        log.info('  -> ' + (result.legal_name || '?') + ' | phone: ' + (result.phone || 'N/A') + ' | email: ' + (result.email || 'N/A'));
        return result;
    }

    if (mode === 'company_mlos' && ids.length > 0) {
        var mlos = await getSponsoredMlos(page, ids[0]);
        log.info('Total unique MLOs: ' + mlos.length);
        var count = 0;
        for (var mi = 0; mi < mlos.length; mi++) {
            if (count >= maxItems) break;
            try {
                var ind = await scrapeMlo(page, mlos[mi].nmls_id);
                ind.sponsor_company_id = ids[0];
                ind.sponsor_name = mlos[mi].name;
                allResults.push(ind);
                count++;
            } catch (e) { log.warning('Failed ' + mlos[mi].nmls_id + ': ' + e.message); }
        }
    } else {
        for (var idi = 0; idi < ids.length; idi++) {
            allResults.push(await scrapeMlo(page, ids[idi]));
        }
    }
    return allResults;
}