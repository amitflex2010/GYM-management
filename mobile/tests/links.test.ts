import { expect, test } from "vitest";
import { parseTapLink } from "../src/links";

const code = "gft_abcDEF123-_456789xyz";

test("reads the code from the link written on a tag", () => {
  expect(parseTapLink(`gymflow://tap?c=${code}`)).toBe(code);
  expect(parseTapLink(`https://gym.example.com/tap?c=${code}`)).toBe(code);
  expect(parseTapLink(`gymflow://tap/?x=1&c=${code}#top`)).toBe(code);
});

test("ignores anything that is not a gate tag link", () => {
  for (const url of [
    null,
    "",
    "gymflow://tap",
    "gymflow://tap?c=",
    "gymflow://tap?c=not-a-code",
    "gymflow://other?c=" + code,
    "http://gym.example.com/tap?c=" + code, // not https
    "https://gym.example.com/other?c=" + code,
    "gymflow://tap?c=%E0%A4%A",
  ]) {
    expect(parseTapLink(url), String(url)).toBeNull();
  }
});
