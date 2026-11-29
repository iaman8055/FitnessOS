import { hrefFor, resolveSection, SURFACES } from "@/config/navigation";

describe("navigation", () => {
  it("gives the member app the five bottom-nav destinations in order", () => {
    expect(SURFACES.member.items.map((i) => i.label)).toEqual(["Home", "Train", "Progress", "Community", "Profile"]);
  });

  it("resolves home, nested and unknown sections", () => {
    const gym = SURFACES.gym;
    expect(resolveSection(gym, undefined)?.label).toBe("Dashboard");
    expect(resolveSection(gym, ["members"])?.label).toBe("Members");
    expect(resolveSection(gym, ["nope"])).toBeUndefined();
  });

  it("builds hrefs from the surface base path", () => {
    const m = SURFACES.member;
    expect(hrefFor(m, m.items[0]!)).toBe("/m");
    expect(hrefFor(m, m.items[1]!)).toBe("/m/train");
  });

  it("keeps slugs unique within each surface", () => {
    for (const config of Object.values(SURFACES)) {
      const slugs = config.items.map((i) => i.slug);
      expect(new Set(slugs).size).toBe(slugs.length);
    }
  });
});
