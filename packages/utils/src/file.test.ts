/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { csvDownload } from "./file";

/** Runs csvDownload and returns what a browser would save: a data URL ends at the first "#". */
const downloadedCsv = async (data: Parameters<typeof csvDownload>[0]) => {
  const link = { href: "", download: "", click: vi.fn() };
  vi.stubGlobal("document", {
    createElement: () => link,
    body: { appendChild: vi.fn(), removeChild: vi.fn() },
  });
  csvDownload(data, "export");
  expect(link.click).toHaveBeenCalledOnce();
  expect(link.download).toBe("export.csv");
  return (await fetch(link.href)).text();
};

afterEach(() => vi.unstubAllGlobals());

describe("csvDownload", () => {
  it("writes plain values without quotes", async () => {
    expect(await downloadedCsv({ Title: "CI token", "Secret key": "plane_api_1" })).toBe(
      "Title,Secret key\nCI token,plane_api_1"
    );
  });

  it("keeps everything after a # in a value", async () => {
    expect(await downloadedCsv({ Title: "CI #2", "Secret key": "plane_api_1" })).toBe(
      "Title,Secret key\nCI #2,plane_api_1"
    );
  });

  it("keeps percent sequences and non-ASCII text as typed", async () => {
    expect(await downloadedCsv({ Title: "50%20 é 日本", Key: "k" })).toBe("Title,Key\n50%20 é 日本,k");
  });

  it("quotes values containing commas, quotes or line breaks", async () => {
    expect(await downloadedCsv({ Title: "Deploy, prod", Description: 'say "hi"\nbye', Key: "k" })).toBe(
      'Title,Description,Key\n"Deploy, prod","say ""hi""\nbye",k'
    );
  });

  it("accepts rows", async () => {
    expect(
      await downloadedCsv([
        ["a", "b"],
        ["1,2", "3"],
      ])
    ).toBe('a,b\n"1,2",3');
  });
});
