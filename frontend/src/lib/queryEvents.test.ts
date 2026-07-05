import test from "node:test";
import assert from "node:assert/strict";

import { normalizeEnvelopeEvent } from "./queryEvents";

test("normalizeEnvelopeEvent unwraps progress payload fields", () => {
  const event = normalizeEnvelopeEvent({
    type: "progress",
    payload: {
      step: "生成SQL",
      status: "running",
    },
  });

  assert.deepEqual(event, {
    type: "progress",
    step: "生成SQL",
    status: "running",
  });
});

test("normalizeEnvelopeEvent unwraps result payload data", () => {
  const rows = [{ 销售额: 41099.5 }];

  const event = normalizeEnvelopeEvent({
    type: "result",
    payload: {
      data: rows,
    },
  });

  assert.deepEqual(event, {
    type: "result",
    data: rows,
  });
});

test("normalizeEnvelopeEvent unwraps error payload message", () => {
  const event = normalizeEnvelopeEvent({
    type: "error",
    payload: {
      message: "boom",
    },
  });

  assert.deepEqual(event, {
    type: "error",
    message: "boom",
  });
});

test("normalizeEnvelopeEvent ignores completed events", () => {
  const event = normalizeEnvelopeEvent({
    type: "completed",
    payload: {},
  });

  assert.equal(event, null);
});
