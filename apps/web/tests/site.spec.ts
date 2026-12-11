import { expect,test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("homepage, accessible public preview, accordion, and theme",async({page})=>{
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"Find your next role. Know why it fits."})).toBeVisible();
  await expect(page.getByRole("link",{name:"NextWork AI home"}).first()).toBeVisible();
  const hero = page.getByRole("region",{name:"Find your next role. Know why it fits."});
  const messages = hero.getByRole("list",{name:"Fictional student conversations"}).getByRole("listitem");
  await expect(messages).toHaveCount(3);
  const portrait = hero.locator('img[src="/peeps/13.svg"]').first();
  await expect.poll(() => portrait.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await expect(hero.getByText("Illustrative example")).toHaveCount(0);
  await expect(hero.getByRole("button",{name:/Play animation|Pause animation/})).toHaveCount(0);
  const firstBubble = messages.first().locator(":scope > div");
  await expect(firstBubble).toHaveCSS("animation-iteration-count","infinite");
  await expect(firstBubble).toHaveCSS("backdrop-filter","blur(9px)");
  await expect.poll(async () => new Set(await messages.allTextContents()).size).toBe(3);
  await page.emulateMedia({ reducedMotion:"reduce" });
  await expect(messages.first()).toHaveCSS("animation-name","none");
  await expect(messages.first().locator(":scope > div")).toHaveCSS("opacity","1");
  await page.getByRole("link",{name:"Explore the product"}).click();
  await page.getByRole("tab",{name:"Find skill gaps"}).click();
  await expect(page.getByRole("heading",{name:"Build a project with a purpose."})).toBeVisible();
  await page.getByRole("tab",{name:"Find skill gaps"}).press("ArrowRight");
  await expect(page.getByRole("tab",{name:"Ask the assistant"})).toBeFocused();
  await page.getByRole("button",{name:"Which opportunities are covered?"}).click();
  await expect(page.getByText("The current catalogue reads supported job boards",{exact:false})).toBeVisible();
  await page.getByRole("button",{name:"Use dark theme"}).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
  await expect(hero).toHaveCSS("background-color","rgb(10, 10, 10)");
  await expect(page.getByRole("banner")).toHaveCSS("border-bottom-color","rgba(0, 0, 0, 0)");
  const report=await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21a","wcag21aa","wcag22aa"]).analyze();
  expect(report.violations).toEqual([]);
});
test("crowd keeps moving and student messages refresh",async({page})=>{
  await page.emulateMedia({ reducedMotion:"no-preference" });
  await page.goto("/");
  const messages = page.getByRole("list",{name:"Fictional student conversations"}).getByRole("listitem");
  await expect(messages.first().locator(":scope > div")).toHaveCSS("opacity","1");
  const initialPosition = await messages.first().evaluate(element => getComputedStyle(element).translate);
  expect(initialPosition).not.toBe("none");
  await expect.poll(() => messages.first().evaluate(element => getComputedStyle(element).translate)).not.toBe(initialPosition);
  const original = await messages.first().textContent();
  await expect(messages.first()).not.toHaveText(original!,{timeout:10000});
  const crowdAnimation = await page.evaluate(() => document.getAnimations().find(animation =>
    animation instanceof CSSAnimation && animation.animationName.endsWith("drift")
  )?.playState);
  expect(crowdAnimation).toBe("running");
  const walkingElements = await page.evaluate(() => document.getAnimations().filter(animation =>
    animation instanceof CSSAnimation && animation.animationName.endsWith("student-walk")
  ).length);
  expect(walkingElements).toBe(6);
});
test("mobile navigation and 320px reflow",async({page})=>{
  await page.setViewportSize({width:320,height:800});
  await page.goto("/");
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBe(320);
  await page.getByRole("button",{name:"Open menu"}).click();
  await page.getByRole("navigation",{name:"Mobile navigation"}).getByRole("link",{name:"Pricing"}).click();
  await expect(page.getByRole("heading",{name:"Private beta",exact:true})).toBeVisible();
});
test("workspace redirects unauthenticated visitors and rejects a malformed token",async({page})=>{
  await page.goto("/app/dashboard");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByText("Operator access token",{exact:true}).click();
  await page.getByLabel("Access token").fill("invalid");
  await page.getByRole("button",{name:"Sign in"}).click();
  await expect(page.getByText("Enter a valid access token issued by your operator.")).toBeVisible();
});
