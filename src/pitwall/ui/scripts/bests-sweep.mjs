/**
 * Mount BESTS on the tick alone, then deliver the bulk on the real poll.
 * The interstitial client sizes can fit the empty ranked card but may need
 * the leaders form once the rows arrive.
 */
export async function measureBestsAfterBulk(page, url, fixture) {
  await page.addInitScript(
    ([payload, bulk, live]) => {
      window.__holdBulk = true;
      window.pywebview = {
        api: {
          get_tick: async (s) => (s === payload.seq ? null : payload),
          get_bulk: async (r) =>
            window.__holdBulk || r === bulk.rev ? null : bulk,
          get_live_lap: async (r) => (r === live.rev ? null : live),
          get_connection: async () => ({ label: "Connected", colour: "#10b981" }),
        },
      };
    },
    fixture,
  );
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await waitForBestsLayout(page, true);
  await page.evaluate(() => {
    window.__holdBulk = false;
  });
  return waitForBestsLayout(page, false);
}

/**
 * Wait for consecutive animation frames with the same rendered form and boxes.
 * Overflow is part of the sample so a stable clipped layout reaches the check.
 */
async function waitForBestsLayout(page, empty) {
  const sample = await page.evaluateHandle(() => ({ previous: "", frames: 0 }));
  try {
    const settled = await page.waitForFunction(
      ({ empty, sample }) => {
        const card = document.querySelector(".left-column .bests");
        const theoretical = card?.querySelector(".bests-theoretical-value");
        const row = theoretical?.closest(".bests-theoretical, .bests-leader");
        const value = theoretical?.textContent?.trim();
        const ranked = !!card?.querySelector(".bests-sections");
        const values = card?.querySelectorAll(".bests-value").length;
        const ready = empty
          ? window.__holdBulk && ranked && values === 0 && value === "—" &&
            card.querySelectorAll(".bests-section .bests-empty").length === 4
          : !window.__holdBulk && values >= 4 && /^\d+:\d{2}\.\d{3}$/.test(value);
        const cardBox = card?.getBoundingClientRect();
        const rowBox = row?.getBoundingClientRect();
        const valueBox = theoretical?.getBoundingClientRect();
        if (!ready || !cardBox?.height || !rowBox?.height || !valueBox?.height ||
            document.fonts.status !== "loaded") {
          sample.previous = "";
          sample.frames = 0;
          return false;
        }

        const column = card.closest(".left-column").getBoundingClientRect();
        const layout = {
          form: ranked ? "ranked" : "leaders",
          values,
          value,
          hidden: card.scrollHeight - card.clientHeight,
          over: cardBox.bottom - column.bottom,
          theoreticalBelow:
            Math.max(rowBox.bottom, valueBox.bottom) - Math.min(cardBox.bottom, column.bottom),
        };
        const signature = JSON.stringify([layout, cardBox, rowBox, valueBox, column]);
        sample.frames = signature === sample.previous ? sample.frames + 1 : 1;
        sample.previous = signature;
        return sample.frames >= 4 && layout;
      },
      { empty, sample },
      { polling: "raf", timeout: 5000 },
    );
    return await settled.jsonValue();
  } catch (error) {
    throw new Error(`waiting for stable ${empty ? "empty" : "populated"} BESTS: ${error.message}`);
  } finally {
    await sample.dispose();
  }
}
