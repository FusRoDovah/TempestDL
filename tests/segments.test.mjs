// Run with: node --test tests/segments.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatTime, keptParts, length, nextJump, parseTime, union } from '../tempestdl/ui/js/segments.js';

const seg = (...pairs) => pairs.map(([start, end]) => ({ start, end }));

test('overlapping segments are joined', () => {
  assert.deepEqual(union(seg([5, 8], [1, 3], [2, 4], [4, 4.5])), seg([1, 4.5], [5, 8]));
});

test('removing leaves the rest', () => {
  const options = { keep: false, separate: false, duration: 10 };
  assert.deepEqual(keptParts(seg([3, 5], [0, 1], [4, 6]), options), seg([1, 3], [6, 10]));
  assert.deepEqual(keptParts(seg([2, 10]), options), seg([0, 2]));
  assert.deepEqual(keptParts(seg([0, 10]), options), []);
  assert.deepEqual(keptParts([], options), []);
});

test('keeping joins neighbours only for one file', () => {
  const songs = seg([4, 8], [0, 4]);
  assert.deepEqual(keptParts(songs, { keep: true, separate: false, duration: 10 }), seg([0, 8]));
  assert.deepEqual(keptParts(songs, { keep: true, separate: true, duration: 10 }), seg([0, 4], [4, 8]));
  assert.equal(length(songs), 8);
});

test('preview jumps over removed parts', () => {
  const parts = seg([1, 3], [6, 10]);
  assert.equal(nextJump(parts, 0), 1);
  assert.equal(nextJump(parts, 2), null);
  assert.equal(nextJump(parts, 2.99), 6);
  assert.equal(nextJump(parts, 6), null);
  assert.equal(nextJump(parts, 9.99), 'end');
});

test('times', () => {
  assert.equal(formatTime(83.456), '1:23.46');
  assert.equal(formatTime(59.999), '1:00.00');
  assert.equal(formatTime(3723), '1:02:03.00');
  assert.ok(Math.abs(parseTime('1:23.46') - 83.46) < 1e-9);
  assert.equal(parseTime('1:02:03'), 3723);
  assert.equal(parseTime('12,5'), 12.5);
  for (const bad of ['', 'abc', '1:', '1.5:20', '1:2:3:4', '-3']) assert.equal(parseTime(bad), null);
});
