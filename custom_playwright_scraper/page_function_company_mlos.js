async function pageFunction(context) {
    var page = context.page;
    var log = context.log;
    var customData = context.customData || {};
    var TWOCAPTCHA_KEY = customData.twocaptchaApiKey || '';
    var companyId = (customData.nmlsIds || [])[0];
    var maxPages = customData.maxPages || 20;

    if (!companyId) {
        return { error: 'No company NMLS ID provided', mlos: [] };
    }

    log.info('Company MLO extraction for NMLS: ' + companyId);

    function rand(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min; }

    function randf(min, max) { return Math.random() * (max - min) + min; }

    async function sleep(ms) { await new Promise(function(r) { setTimeout(r, ms); }); }

    async function humanClick(locator) {
        var el = locator;
        if (typeof locator === 'object' && locator.first) {
            el = locator.first();
        }
        if (!(await el.isVisible().catch(function() { return false; }))) return false;
        var box = await el.boundingBox();
        if (!box) return false;
        var tx = box.x + box.width * randf(0.2, 0.8);
        var ty = box.y + box.height * randf(0.2, 0.8);
        var sx = tx + rand(-50, 50);
        var sy = ty + rand(-50, 50);
        var steps = rand(8, 15);
        // Move in a non-linear path (slight arc)
        await page.mouse.move(sx, sy, { steps: Math.floor(steps / 2) });
        await sleep(rand(50, 150));
        await page.mouse.move(tx, ty, { steps: Math.floor(steps / 2) });
        await sleep(rand(80, 250));
        await page.mouse.click(tx, ty);
        return true;
    }

    async function humanType(locator, text) {
        var el = locator;
        if (typeof locator === 'object' && locator.first) {
            el = locator.first();
        }
        if (!(await el.isVisible().catch(function() { return false; }))) return;
        await el.click();
        await sleep(rand(200, 500));
        await el.fill('');
        for (var c = 0; c < text.length; c++) {
            await el.type(text[c], { delay: rand(30, 120) });
        }
    }

    async function solveCaptcha() {
        if (page.url().indexOf('TuringTest') < 0) return false;
        log.info('CAPTCHA detected, solving...');
        await sleep(rand(1000, 2000));
        var cb = page.locator('#ctl00_MainContent_cbxAgreeToTerms');
        if (await cb.isVisible().catch(function() { return false; })) {
            await humanClick(cb);
            await sleep(rand(800, 1500));
        }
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
        if (!b64) return false;
        var createResp = await fetch('https://api.2captcha.com/createTask', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ clientKey: TWOCAPTCHA_KEY, task: { type: 'ImageToTextTask', body: b64, case: true } })
        });
        var createData = await createResp.json();
        if (createData.errorId !== 0) return false;
        var taskId = createData.taskId;
        var solution = null;
        for (var i = 0; i < 60; i++) {
            await sleep(5000);
            var pollResp = await fetch('https://api.2captcha.com/getTaskResult', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ clientKey: TWOCAPTCHA_KEY, taskId: taskId })
            });
            var pollData = await pollResp.json();
            if (pollData.status === 'ready') { solution = pollData.solution.text; break; }
        }
        if (!solution) return false;
        await humanType(page.locator('#ctl00_MainContent_txtTuringText'), solution);
        await sleep(rand(300, 800));
        var btn = page.locator('#ctl00_MainContent_btnContinue');
        if (await btn.isVisible().catch(function() { return false; })) {
            await humanClick(btn);
        } else {
            await page.evaluate(function() { var f = document.forms[0]; if (f) f.submit(); });
        }
        await page.waitForTimeout(rand(4000, 6000));
        return true;
    }

    async function extractResults() {
        return await page.evaluate(function() {
            var individuals = [];
            var companies = [];
            var allEls = document.querySelectorAll('[onclick]');
            for (var e = 0; e < allEls.length; e++) {
                var oc = allEls[e].getAttribute('onclick') || '';
                var text = (allEls[e].textContent || '').trim();
                if (!text || text.length < 2) continue;
                var indMatch = oc.match(/INDIVIDUAL\/(\d+)/);
                var compMatch = oc.match(/COMPANY\/(\d+)/);
                if (indMatch) {
                    var exists = false;
                    for (var i = 0; i < individuals.length; i++) {
                        if (individuals[i].nmls_id === indMatch[1]) { exists = true; break; }
                    }
                    if (!exists) {
                        individuals.push({
                            name: text,
                            nmls_id: indMatch[1],
                            url: 'https://www.nmlsconsumeraccess.org/EntityDetails.aspx/INDIVIDUAL/' + indMatch[1]
                        });
                    }
                } else if (compMatch) {
                    var cExists = false;
                    for (var c = 0; c < companies.length; c++) {
                        if (companies[c].nmls_id === compMatch[1]) { cExists = true; break; }
                    }
                    if (!cExists) {
                        companies.push({
                            name: text,
                            nmls_id: compMatch[1],
                            url: 'https://www.nmlsconsumeraccess.org/EntityDetails.aspx/COMPANY/' + compMatch[1]
                        });
                    }
                }
            }
            return { individuals: individuals, companies: companies };
        });
    }

    // Step 1: Go to main page
    log.info('Step 1: Loading main page...');
    await page.goto('https://www.nmlsconsumeraccess.org/', {
        waitUntil: 'domcontentloaded', timeout: 60000
    });
    await sleep(rand(2000, 4000));
    await solveCaptcha();

    // Step 2: Search for company
    log.info('Step 2: Searching for company NMLS ID: ' + companyId);
    await page.goto('https://www.nmlsconsumeraccess.org/Home.aspx/SubSearch?searchText=' + companyId, {
        waitUntil: 'domcontentloaded', timeout: 60000
    });
    await sleep(rand(2000, 4000));
    await solveCaptcha();

    // Step 3: Wait for AJAX results
    log.info('Step 3: Waiting for search results...');
    await sleep(rand(7000, 10000));

    // Step 4: Extract all individuals across pages
    var allMlos = [];
    var seenIds = {};
    var currentPage = 0;

    while (currentPage < maxPages) {
        currentPage++;
        await sleep(rand(1500, 3000));
        var results = await extractResults();

        var newCount = 0;
        for (var i = 0; i < results.individuals.length; i++) {
            if (!seenIds[results.individuals[i].nmls_id]) {
                seenIds[results.individuals[i].nmls_id] = true;
                allMlos.push(results.individuals[i]);
                newCount++;
            }
        }

        log.info('Page ' + currentPage + ': ' + results.individuals.length + ' individuals (+' + newCount + ' new, ' + allMlos.length + ' total)');

        // Check if we need to scroll to find pagination controls
        await page.evaluate(function() { window.scrollTo(0, document.body.scrollHeight); });
        await sleep(rand(1000, 2000));

        // Human-like click on NEXT
        var clicked = false;
        var nextSelectors = [
            'a:has-text("NEXT"):not([class*="disabled"])',
            'a:has-text("Next"):not([class*="disabled"])',
            'a.next:not([disabled])'
        ];
        for (var ns = 0; ns < nextSelectors.length && !clicked; ns++) {
            var nextBtn = page.locator(nextSelectors[ns]).first();
            if (await nextBtn.isVisible().catch(function() { return false; })) {
                clicked = await humanClick(nextBtn);
                if (clicked) log.info('Clicked NEXT');
            }
        }

        // Try page number links if NEXT not found
        if (!clicked) {
            for (var pn = 2; pn <= maxPages + 1 && !clicked; pn++) {
                var pl = page.locator('a:has-text("Page ' + pn + '")').first();
                if (await pl.isVisible().catch(function() { return false; })) {
                    clicked = await humanClick(pl);
                    if (clicked) log.info('Clicked Page ' + pn);
                }
            }
        }

        if (!clicked) {
            log.info('No more pages');
            break;
        }

        await sleep(rand(5000, 8000));
    }

    log.info('Final: ' + allMlos.length + ' unique MLOs for company ' + companyId);
    return {
        mode: 'company_mlos',
        company_id: companyId,
        total_mlos: allMlos.length,
        mlos: allMlos
    };
}
