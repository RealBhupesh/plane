/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TProject } from "@plane/types";
import { orderProjects } from "./project";

const projects = [
  { id: "middle", created_at: "2026-02-01T00:00:00Z" },
  { id: "oldest", created_at: "2026-01-01T00:00:00Z" },
  { id: "newest", created_at: "2026-03-01T00:00:00Z" },
] as unknown as TProject[];

describe("orderProjects", () => {
  it("sorts by creation date in both directions", () => {
    expect(orderProjects(projects, "created_at").map((p) => p.id)).toEqual(["oldest", "middle", "newest"]);
    expect(orderProjects(projects, "-created_at").map((p) => p.id)).toEqual(["newest", "middle", "oldest"]);
  });
});
