const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  try {
    await page.goto('http://127.0.0.1:8000/visualizer.html', { waitUntil: 'networkidle' });
    console.log('Loaded page, url:', page.url());
    await page.waitForSelector('#canvas-container canvas', { timeout: 5000 });
    console.log('Canvas present');
    const nodeCount = await page.evaluate(() => {
      if (window.scene) {
        return scene.children.filter(c => c.userData && c.userData.node).length;
      }
      return 0;
    });
    console.log('nodeCount', nodeCount);
    if (nodeCount > 0) {
      const coords = await page.evaluate(() => {
        const node = scene.children.find(c => c.userData && c.userData.node);
        if (!node) return null;
        const pos = node.position.clone();
        const vec = pos.clone().project(camera);
        const x = (vec.x + 1) / 2 * window.innerWidth;
        const y = (-vec.y + 1) / 2 * window.innerHeight;
        return {x, y};
      });
      if (!coords) {
        console.log('No coords computed');
      } else {
        console.log('Clicking at', coords.x, coords.y);
        await page.mouse.click(coords.x, coords.y);
        await page.waitForTimeout(1000);
        const shockVisible = await page.evaluate(() => {
          const node = scene.children.find(c => c.userData && c.userData.node);
          return node && node.userData.node.shockwire && node.userData.node.shockwire.visible;
        });
        console.log('Shockwire visible after click?', shockVisible);
      }
    }
    // capture console errors
    const errors = await page.evaluate(() => window.__errors || []);
    console.log('Captured errors', errors);
  } catch (e) {
    console.error('Error in test', e);
  } finally {
    await browser.close();
  }
})();
