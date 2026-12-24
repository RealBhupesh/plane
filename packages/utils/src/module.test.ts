/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { IModule, TModuleOrderByOptions } from "@plane/types";
import { orderModules } from "./module";

// The first and last entries are neither the smallest nor the largest, so input order never passes for sorted.
const modules = [
  { id: "mid", total_issues: 5, target_date: "2026-05-01", created_at: "2026-02-01T00:00:00Z" },
  { id: "low", total_issues: 0, target_date: null, created_at: "2026-01-01T00:00:00Z" },
  { id: "high", total_issues: 12, target_date: "2026-09-01", created_at: "2026-04-01T00:00:00Z" },
  { id: "next", total_issues: 7, target_date: "2026-06-01", created_at: "2026-03-01T00:00:00Z" },
] as unknown as IModule[];

const order = (key: TModuleOrderByOptions) => orderModules(modules, key).map((m) => m.id);

describe("orderModules", () => {
  it.each(["issues_length", "created_at"] as const)("sorts by %s in both directions", (key) => {
    expect(order(key)).toEqual(["low", "mid", "next", "high"]);
    expect(order(`-${key}`)).toEqual(["high", "next", "mid", "low"]);
  });

  it("sorts by target date and keeps modules without one last in both directions", () => {
    expect(order("target_date")).toEqual(["mid", "next", "high", "low"]);
    expect(order("-target_date")).toEqual(["high", "next", "mid", "low"]);
  });
});
