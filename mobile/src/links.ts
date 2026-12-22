/** What a gate tag says. The code is the secret that tells the server which gym and branch. */
export const TAG_CODE = /^gft_[A-Za-z0-9_-]{8,100}$/;

/**
 * The tag code in a link such as `gymflow://tap?c=gft_...` or `https://gym.example.com/tap?c=gft_...`.
 * Returns null for anything else, so a stray link never reaches the server.
 */
export function parseTapLink(url: string | null | undefined): string | null {
  if (!url) return null;
  const match = /^(?:gymflow:\/\/tap|https:\/\/[^/?#]+\/tap)\/?\?(.*?)(?:#.*)?$/.exec(url.trim());
  if (!match) return null;
  for (const pair of match[1].split("&")) {
    const [key, value = ""] = pair.split("=");
    if (key === "c") {
      let code = value;
      try {
        code = decodeURIComponent(value);
      } catch {
        return null;
      }
      return TAG_CODE.test(code) ? code : null;
    }
  }
  return null;
}
