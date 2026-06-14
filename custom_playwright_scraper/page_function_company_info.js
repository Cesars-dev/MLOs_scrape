async function pageFunction(context) {
    var page = context.page;
    var log = context.log;
    var customData = context.customData || {};
    var TWOCAPTCHA_KEY = customData.twocaptchaApiKey || '';
    var nmlsId = (customData.nmlsIds || [])[0] || '1020884';

    var R = function(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min; };
    var Rf = function(min, max) { return Math.random() * (max - min) + min; };
    var Z = function(ms) { return new Promise(function(r) { setTimeout(r, ms); }); };

    async function hClick(loc) {
        var el = typeof loc.first === 'function' ? loc.first() : loc;
        if (!(await el.isVisible().catch(function() { return false; }))) return false;
        var box = await el.boundingBox();
        if (!box) return false;
        var tx = box.x + box.width * Rf(0.2, 0.8);
        var ty = box.y + box.height * Rf(0.2, 0.8);
        await page.mouse.move(tx + R(-50, 50), ty + R(-50, 50), { steps: R(4, 8) });
        await Z(R(50, 150));
        await page.mouse.move(tx, ty, { steps: R(4, 8) });
        await Z(R(80, 250));
        await page.mouse.click(tx, ty);
        return true;
    }

    async function hType(loc, text) {
        var el = typeof loc.first === 'function' ? loc.first() : loc;
        if (!(await el.isVisible().catch(function() { return false; }))) return;
        await el.click();
        await Z(R(200, 500));
        await el.fill('');
        for (var c = 0; c < text.length; c++) {
            await el.type(text[c], { delay: R(30, 120) });
        }
    }

    async function solveAndWait(label) {
        log.info('Solving CAPTCHA (' + label + ')...');
        var solved = false;
        for (var attempt = 0; attempt < 3; attempt++) {
            if (page.url().indexOf('TuringTest') < 0) {
                solved = true;
                break;
            }
            log.info('  CAPTCHA attempt ' + (attempt + 1));
            await Z(R(1000, 2000));
            var cb = page.locator('#ctl00_MainContent_cbxAgreeToTerms');
            if (await cb.isVisible().catch(function() { return false; })) {
                await hClick(cb);
                await Z(R(800, 1500));
            }
            var b64 = await page.evaluate(function() {
                var img = document.querySelector('img[alt="CAPTCHA"]');
                if (!img || img.naturalWidth === 0) return null;
                var c = document.createElement('canvas');
                c.width = img.naturalWidth; c.height = img.naturalHeight;
                var ctx = c.getContext('2d');
                ctx.drawImage(img, 0, 0);
                return c.toDataURL('image/png').split(',')[1];
            });
            if (!b64) { solved = true; break; }
            log.info('  Sending to 2Captcha...');
            var cr = await fetch('https://api.2captcha.com/createTask', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ clientKey: TWOCAPTCHA_KEY, task: { type: 'ImageToTextTask', body: b64, case: true } })
            });
            var cd = await cr.json();
            if (cd.errorId !== 0) { await Z(3000); continue; }
            var sol = null;
            for (var i = 0; i < 60; i++) {
                await Z(5000);
                var pr = await fetch('https://api.2captcha.com/getTaskResult', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ clientKey: TWOCAPTCHA_KEY, taskId: cd.taskId })
                });
                var pd = await pr.json();
                if (pd.status === 'ready') { sol = pd.solution.text; break; }
            }
            if (!sol) { await Z(3000); continue; }
            log.info('  CAPTCHA solved: "' + sol + '"');
            await hType(page.locator('#ctl00_MainContent_txtTuringText'), sol);
            await Z(R(300, 800));
            var btn = page.locator('#ctl00_MainContent_btnContinue');
            if (await btn.isVisible().catch(function() { return false; })) {
                await hClick(btn);
            } else {
                await page.evaluate(function() { var f = document.forms[0]; if (f) f.submit(); });
            }
            await Z(R(4000, 6000));
            solved = true;
            break;
        }
        return solved;
    }

    // Warmup
    log.info('Warming up on main page...');
    await page.goto('https://www.nmlsconsumeraccess.org/', { waitUntil: 'domcontentloaded', timeout: 30000 });
    await Z(R(2000, 3000));
    await solveAndWait('main');

    // Navigate to search results (reliable — same approach as company_mlos)
    log.info('Searching for company NMLS ID: ' + nmlsId);
    await page.goto('https://www.nmlsconsumeraccess.org/Home.aspx/SubSearch?searchText=' + nmlsId, {
        waitUntil: 'domcontentloaded', timeout: 60000
    });
    await Z(R(2000, 4000));
    await solveAndWait('search');
    await Z(R(7000, 10000));

    // Extract company info from search results
    var result = await page.evaluate(function(nmlsId) {
        var r = { nmls_id: nmlsId, legal_name: '' };
        var allEls = document.querySelectorAll('[onclick]');
        for (var e = 0; e < allEls.length; e++) {
            var oc = allEls[e].getAttribute('onclick') || '';
            var text = (allEls[e].textContent || '').trim();
            if (!text) continue;
            var compMatch = oc.match(/COMPANY\/(\d+)/);
            if (compMatch && compMatch[1] === nmlsId) {
                r.legal_name = text;
                break;
            }
        }
        return r;
    }, nmlsId);

    log.info('Company: "' + result.legal_name + '" (NMLS #' + result.nmls_id + ')');

    if (!result.legal_name) {
        log.warning('Company name not found in search results');
    }

    return result;
}
