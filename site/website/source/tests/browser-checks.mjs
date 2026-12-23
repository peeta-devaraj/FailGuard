// Accepts a browser tab with a Playwright interface.
export async function checkBrowser(tab) {
  const page = tab.playwright;
  const results = [];
  const check = (name, condition) => {
    if (!condition) throw new Error(name);
    results.push(name);
  };
  const readMedia = () => page.evaluate(() =>
    Array.from(document.querySelectorAll('.recording video')).map(video => ({
      time: video.currentTime, paused: video.paused, ready: video.readyState,
    })));
  const chooseMethod = async (side, method) => {
    await page.getByRole('button', { name: new RegExp(`^${side} comparison method`) }).click();
    await page.getByRole('button', { name: method, exact: true }).click();
  };

  const play = page.getByRole('button', { name: 'Compare recovery', exact: true });
  const pause = page.getByRole('button', { name: 'Pause paired recordings', exact: true });
  const slider = page.getByRole('slider', { name: 'Shared playback time', exact: true });
  const casePicker = page.getByRole('button', { name: 'Change recorded case', exact: true });

  await page.getByRole('heading', { name: 'A retry finishes the stack', exact: true }).waitFor();
  check('Original comparison opens with No recovery versus Fixed retry at 0.00s',
    await page.getByRole('button', { name: 'Left comparison method, No recovery', exact: true }).isVisible() &&
    await page.getByRole('button', { name: 'Right comparison method, Fixed retry', exact: true }).isVisible() &&
    (await readMedia()).every(video => video.time === 0));
  await play.click();
  await page.locator('.transport-meta output').filter({ hasText: /^1\.\d{2}/ }).waitFor({ timeoutMs: 12000 });
  await pause.click();
  let media = await readMedia();
  check('Paired videos advance and pause within one 20 Hz frame',
    media.every(video => video.paused && video.time >= .8) && Math.abs(media[0].time - media[1].time) <= .05);
  await slider.press('End');
  media = await readMedia();
  check('Unequal-length recordings hold their real final frames',
    Math.abs(media[0].time - 9.95) < .02 && Math.abs(media[1].time - 7.30) < .02);
  await chooseMethod('Right', 'Frozen DQN · seed 1');
  await page.locator('.play-button:enabled').waitFor();
  check('Native DQN task failure is separate from physical action completion',
    await page.locator('.monitor.dqn_seed_1').getByText('Task not completed', { exact: true }).isVisible() &&
    await page.locator('.monitor.dqn_seed_1').getByText('2/2', { exact: true }).isVisible());
  await page.getByRole('radio', { name: 'Frozen DQN', exact: true }).press('Space');
  check('The selected trace and event list switch to the right method',
    await page.getByRole('img', { name: /Past detector scores.*Frozen DQN/ }).isVisible() &&
    await page.getByRole('button', { name: /Realign starts/ }).count() > 0);
  await page.getByRole('button', { name: /2\.00s Grasp failure onset/ }).click();
  media = await readMedia();
  check('Evaluator frame 41 seeks both recordings to 2.00s', media.every(video => Math.abs(video.time - 2) < .02));
  const inspect = page.getByRole('slider', { name: 'Inspect revealed detector samples', exact: true });
  const paths = await page.evaluate(() => Array.from(document.querySelectorAll('.trace-path'), path => path.getAttribute('d')));
  await inspect.press('Home');
  await inspect.press('ArrowRight');
  check('Keyboard chart inspection leaves playback and the causal trace unchanged',
    (await inspect.getAttribute('aria-valuetext')).startsWith('Time 0.05s,') &&
    await inspect.getAttribute('max') === '40' &&
    (await readMedia()).every(video => Math.abs(video.time - 2) < .02) &&
    JSON.stringify(paths) === JSON.stringify(await page.evaluate(() =>
      Array.from(document.querySelectorAll('.trace-path'), path => path.getAttribute('d')))));

  await casePicker.click();
  await page.getByRole('combobox', { name: 'Disturbance', exact: true }).selectOption('grasp_disruption');
  await page.getByRole('heading', { name: 'Recovering after a dropped grasp', exact: true }).waitFor();
  check('Changing the case restores the initial pair and selects the authentic second recording',
    await page.getByText('Recorded outcome · 159 controls', { exact: true }).isVisible() &&
    await page.getByRole('button', { name: 'Right comparison method, Fixed retry', exact: true }).isVisible());
  await page.getByRole('combobox', { name: 'Severity', exact: true }).selectOption('high');
  await page.getByRole('combobox', { name: 'Severity', exact: true }).press('Escape');
  check('Incompatible filters show a reset action',
    await page.getByRole('button', { name: 'Reset filters', exact: true }).isVisible());
  await page.getByRole('button', { name: 'Reset filters', exact: true }).click();
  await page.getByRole('button', { name: 'Watch the 60s demo', exact: true }).click();
  await page.getByRole('dialog').waitFor();
  check('The demo exposes the original caption track and transcript',
    await page.getByRole('link', { name: 'Read the transcript', exact: true }).isVisible() &&
    await page.locator('dialog track[kind="captions"]').count() === 1);
  await page.getByRole('button', { name: 'Close demo', exact: true }).click();
  check('Held-out results remain 36/36, 19/36, and 16/36',
    await page.locator('.result-value').allTextContents().then(values => values.join(',') === '36/36,19/36,16/36'));
  check('The built page contains no design-review links',
    await page.locator('a[href*="palette"], a[href*="design-review"]').count() === 0);
  return { status: 'passed', checks: results };
}
