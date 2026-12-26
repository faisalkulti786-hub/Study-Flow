const {chromium}=require(process.env.PLAYWRIGHT_PATH||'playwright');
const {spawn}=require('child_process'), readline=require('readline'),assert=require('assert');
(async()=>{
const child=spawn(process.env.PYTHON||'python3',['browser_bridge.py'],{cwd:__dirname,stdio:['pipe','pipe','inherit']});
const lines=readline.createInterface({input:child.stdout});let resolver;lines.on('line',s=>{if(resolver){resolver(JSON.parse(s));resolver=null}});
let lock=Promise.resolve();function flask(d){let p=lock.then(()=>new Promise(resolve=>{resolver=resolve;child.stdin.write(JSON.stringify(d)+'\n')}));lock=p.catch(()=>{});return p}
let browser;try{
 browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined,headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 let errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('http://studyflow.test/**',async route=>{let req=route.request(),u=new URL(req.url());let r=await flask({url:u.pathname+u.search,method:req.method(),headers:req.headers(),body:req.postData()});if(r.error)throw Error(r.error);await route.fulfill({status:r.status,headers:r.headers,body:Buffer.from(r.body,'base64')})});
 await page.goto('http://studyflow.test/');await page.locator('[data-demo=mentor]').click();await page.locator('.hero').waitFor();
 await page.locator('[data-page=predict]').click();await page.locator('#forecast .gauge').waitFor();
 let a=await page.locator('#forecast .gauge b').innerText();await page.locator('#high').click();await page.waitForFunction(x=>document.querySelector('#forecast .gauge b')?.textContent!==x,a);
 await page.locator('[data-page=models]').click();await page.locator('#modelOut svg').first().waitFor();assert(await page.locator('#modelOut svg').count()===2);
 await page.locator('[data-page=students]').click();await page.locator('[data-open]').first().click();await page.locator('#pdf').waitFor();await page.locator('#closeModal').click();
 await page.locator('[data-page=roadmap]').click();await page.locator('#makePlan').click();await page.locator('[data-task]').first().waitFor();await page.locator('[data-task]').first().check();
 await page.locator('[data-page=emails]').click();await page.locator('#sendPreview').click();await page.locator('#mailLog details').first().waitFor();
 await page.locator('[data-page=overview]').click();await page.locator('.hero').waitFor();await page.screenshot({path:'../desktop-dark.png'});
 await page.locator('#theme').click();await page.screenshot({path:'../desktop-light.png'});
 await page.setViewportSize({width:390,height:844});await page.locator('[data-page=predict]').click();await page.locator('#forecast .gauge').waitFor();
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:'../mobile-light.png',fullPage:true});
 await page.locator('[data-page=settings]').click();await page.locator('#theme2').click();await page.locator('[data-page=predict]').click();await page.locator('#forecast .gauge').waitFor();assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:'../mobile-dark.png',fullPage:true});
 assert.deepEqual(errors,[]);console.log('Browser checks passed: login, two predictions, model charts, learner drawer, tasks, email preview, both themes and viewport widths');
 }finally{if(browser)await browser.close();child.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
