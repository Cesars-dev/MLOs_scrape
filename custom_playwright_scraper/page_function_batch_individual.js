async function pageFunction(context) {
    var page = context.page;
    var log = context.log;
    var customData = context.customData || {};
    var TWOCAPTCHA_KEY = customData.twocaptchaApiKey || '';
    var mlosToProcess = customData.mlos || [];

    if (mlosToProcess.length === 0) {
        return { error: 'No MLOs provided in customData.mlos', total_processed: 0, results: [] };
    }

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
        log.info('  CAPTCHA check (' + label + ')...');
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

    async function extractIndividual(nmlsId) {
        var hasContent = await page.evaluate(function() {
            var text = document.body ? document.body.textContent || '' : '';
            return { hasNmls: text.indexOf('NMLS ID:') >= 0, len: text.length };
        });

        if (!hasContent.hasNmls) {
            await Z(5000);
            hasContent = await page.evaluate(function() {
                var text = document.body ? document.body.textContent || '' : '';
                return { hasNmls: text.indexOf('NMLS ID:') >= 0, len: text.length };
            });
        }

        if (!hasContent.hasNmls) {
            return { nmls_id: nmlsId, url: 'https://www.nmlsconsumeraccess.org/EntityDetails.aspx/INDIVIDUAL/' + nmlsId, error: 'Page content not loaded' };
        }

        var targetCompanyId = customData.company_id || '';
        var result = await page.evaluate(function(args) {
            var nmlsId = args.nmlsId;
            var targetCompanyId = args.targetCompanyId;
            var r = { nmls_id: nmlsId, url: 'https://www.nmlsconsumeraccess.org/EntityDetails.aspx/INDIVIDUAL/' + nmlsId, name: '', phones: [], email: '', current_sponsor: '', sponsors: [], authorized_company: '', authorized_nmls_id: '', authorized_entities: [], employment: [] };
            var text = document.body ? document.body.textContent || '' : '';

            var ni = text.indexOf('NMLS ID:');
            if (ni > 0) {
                var before = text.substring(0, ni);
                var lines = before.split('\n');
                for (var i = lines.length - 1; i >= 0; i--) {
                    var t = lines[i].trim().replace(/\u00a0/g, ' ');
                    if (t && t.length > 5 && 'skip home javascript content'.indexOf(t.toLowerCase()) < 0) {
                        r.name = t; break;
                    }
                }
            }

            var pm = text.match(/(?:1[-.\s]?)?\(?(\d{3})\)?[-.\s]?(\d{3})[-.\s]?(\d{4})/g) || [];
            var seen = {};
            for (var p = 0; p < pm.length; p++) {
                var raw = pm[p].replace(/[^0-9]/g, '').slice(-10);
                if (raw.length === 10 && !seen[raw]) {
                    seen[raw] = true;
                    r.phones.push('(' + raw.slice(0,3) + ') ' + raw.slice(3,6) + '-' + raw.slice(6));
                }
            }

            var em = text.match(/[\w.+-]+@[\w-]+\.\w+/);
            if (em) r.email = em[0];

            var nl = text.replace(/\u00a0/g, ' ').split('\n');
            var clean = [];
            for (var i = 0; i < nl.length; i++) {
                var t = nl[i].trim();
                if (t) clean.push(t);
            }

            var fsStart = -1;
            for (var i = 0; i < clean.length; i++) {
                if (clean[i] === 'Financial Services') { fsStart = i; break; }
            }

            if (fsStart > 0) {
                var fieldKeys = ['from', 'to', 'employer', 'position', 'city', 'state', 'zip', 'isFinServ'];
                var entry = {};
                var fIdx = 0;
                var stopSections = ['office locations', 'state licenses/registrations', 'resident/registered agent',
                    'regulatory actions', 'other trade names', 'branch locations', 'other names'];

                for (var i = fsStart + 1; i < clean.length; i++) {
                    var line = clean[i];
                    var lc = line.toLowerCase();
                    if (line === 'From' || line === 'To' || line === 'Employer' || line === 'Position' ||
                        line === 'City' || line === 'State' || line === 'Zip Code') continue;
                    if (line === 'Financial Services' || line === 'Employment') continue;
                    var isStop = false;
                    for (var s = 0; s < stopSections.length; s++) {
                        if (lc.indexOf(stopSections[s]) >= 0) { isStop = true; break; }
                    }
                    if (isStop) break;
                    if (line === 'Engaged in other businesses' || line === 'Education' || line === 'Disclosure') break;

                    entry[fieldKeys[fIdx]] = line;
                    fIdx++;
                    if (fIdx >= 8) {
                        entry.isCurrent = entry.to === 'Present';
                        r.employment.push(entry);
                        if (entry.isCurrent && entry.isFinServ === 'Yes' && entry.employer) {
                            if (!r.current_sponsor) r.current_sponsor = entry.employer;
                            if (r.sponsors.indexOf(entry.employer) === -1) {
                                r.sponsors.push(entry.employer);
                            }
                        }
                        entry = {};
                        fIdx = 0;
                    }
                }
            }

            // SOURCE 1: "Authorized to Represent" heading (exact match)
            var authIdx = -1;
            for (var i = 0; i < clean.length; i++) {
                var lc = clean[i].toLowerCase();
                if (lc.indexOf('authorized to represent') >= 0) { authIdx = i; break; }
            }
            if (authIdx >= 0) {
                var authCompany = '';
                for (var i = authIdx + 1; i < Math.min(authIdx + 20, clean.length); i++) {
                    var l = clean[i];
                    var lc2 = l.toLowerCase();
                    if (lc2.indexOf('view previously authorized') >= 0) break;
                    if (lc2.indexOf('engaged in other businesses') >= 0) break;
                    if (lc2.indexOf('financial services') >= 0) break;
                    if (lc2 === 'None') break;
                    if (l === ':') continue;
                    var coMatch = l.match(/^Company:\s*(.+)/i);
                    if (coMatch) { authCompany = coMatch[1].trim(); continue; }
                    var idMatch = l.match(/NMLS\s*ID:\s*(\d+)/i);
                    if (idMatch) {
                        r.authorized_entities.push({ company: authCompany, nmls_id: idMatch[1] });
                        if (!r.authorized_company) r.authorized_company = authCompany;
                        if (!r.authorized_nmls_id) r.authorized_nmls_id = idMatch[1];
                        authCompany = '';
                    } else if (l.match(/:\s*$/)) {
                        continue;
                    }
                }
            }

            // SOURCE 2: NMLS ID text scan (always runs, dedup by NMLS ID)
            if (targetCompanyId && targetCompanyId.length > 0) {
                var rawText = document.body ? document.body.textContent || '' : '';
                rawText = rawText.replace(/\u00a0/g, ' ');
                var safeId = targetCompanyId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                var companyIdRegex = new RegExp('NMLS\\s*ID:\\s*' + safeId, 'i');
                var matchResult = companyIdRegex.exec(rawText);
                if (matchResult) {
                    var textBefore = rawText.substring(0, matchResult.index);
                    var precedingLines = textBefore.split('\n');
                    var companyName = '';
                    for (var j = precedingLines.length - 1; j >= 0; j--) {
                        var t = precedingLines[j].trim();
                        if (t && t.length > 3 && !t.match(/^[:\-.\s]*$/) &&
                            t.toLowerCase().indexOf('authorized') < 0 &&
                            t.toLowerCase().indexOf('represent') < 0 &&
                            t.toLowerCase().indexOf('financial') < 0 &&
                            t.toLowerCase().indexOf('employment') < 0 &&
                            t.toLowerCase().indexOf('nmls consumer') < 0 &&
                            t.toLowerCase().indexOf('page') < 0 &&
                            t.toLowerCase().indexOf('home') < 0 &&
                            t.toLowerCase().indexOf('skip') < 0 &&
                            t.toLowerCase().indexOf('javascript') < 0) {
                            companyName = t;
                            break;
                        }
                    }
                    // Dedup: only add if not already present
                    var isDup = false;
                    for (var e = 0; e < r.authorized_entities.length; e++) {
                        if (r.authorized_entities[e].nmls_id === targetCompanyId) {
                            isDup = true;
                            break;
                        }
                    }
                    if (!isDup) {
                        r.authorized_entities.push({
                            company: companyName,
                            nmls_id: targetCompanyId
                        });
                        if (!r.authorized_company) r.authorized_company = companyName;
                        if (!r.authorized_nmls_id) r.authorized_nmls_id = targetCompanyId;
                    }
                }
            }

            r.employment = r.employment.filter(function(e) { return e.isCurrent; });

            return r;
        }, {nmlsId: nmlsId, targetCompanyId: targetCompanyId});

        return result;
    }

    log.info('Warming up on main page...');
    await page.goto('https://www.nmlsconsumeraccess.org/', { waitUntil: 'domcontentloaded', timeout: 30000 });
    await Z(R(2000, 3000));
    await solveAndWait('main');

    var results = [];
    var total = mlosToProcess.length;
    var errors = 0;

    for (var idx = 0; idx < total; idx++) {
        var mlo = mlosToProcess[idx];
        var nmlsId = mlo.nmls_id;
        var mloName = mlo.name || '';

        log.info('[' + (idx + 1) + '/' + total + '] ' + mloName + ' (' + nmlsId + ')...');

        try {
            await page.goto('https://www.nmlsconsumeraccess.org/EntityDetails.aspx/INDIVIDUAL/' + nmlsId, {
                waitUntil: 'domcontentloaded', timeout: 60000
            });
            await Z(R(3000, 5000));
            await solveAndWait('ind_' + nmlsId);
            await Z(5000);
            await page.evaluate(function() { window.scrollTo(0, document.body.scrollHeight); });
            await Z(3000);

            var individualResult = await extractIndividual(nmlsId);

            individualResult.url = mlo.url || '';

            if (!individualResult.name && mloName) {
                individualResult.name_from_search = mloName;
            }

            results.push(individualResult);

            if (individualResult.error) {
                errors++;
                log.info('  ERROR: ' + individualResult.error);
            } else {
                log.info('  name=' + individualResult.name + ' phones=' + individualResult.phones.length + ' sponsor=' + individualResult.current_sponsor);
            }
        } catch (e) {
            errors++;
            results.push({ nmls_id: nmlsId, name: mloName, url: mlo.url || '', error: 'Exception: ' + e.message });
            log.info('  EXCEPTION: ' + e.message);
        }
    }

    log.info('Done: ' + total + ' processed, ' + errors + ' errors');

    return {
        source: 'batch_individual',
        company_id: customData.company_id || '',
        total_mlos: total,
        successes: total - errors,
        errors: errors,
        results: results
    };
}
