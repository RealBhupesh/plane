/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import { EViewAccess } from "@plane/types";
import type { IProjectView } from "@plane/types";
import { shouldFilterView } from "./project-views";

const view = { created_by: "user-1", access: EViewAccess.PUBLIC, is_favorite: false } as unknown as IProjectView;

describe("shouldFilterView", () => {
  it("requires every filter to match, whichever order they were applied in", () => {
    const view_type = [EViewAccess.PUBLIC];
    expect(shouldFilterView(view, { owned_by: ["user-2"], view_type })).toBe(false);
    expect(shouldFilterView(view, { view_type, owned_by: ["user-2"] })).toBe(false);
    expect(shouldFilterView(view, { owned_by: ["user-1"], view_type })).toBe(true);
  });

  it("rejects a view of another access type", () => {
    expect(shouldFilterView(view, { owned_by: ["user-1"], view_type: [EViewAccess.PRIVATE] })).toBe(false);
  });
});
