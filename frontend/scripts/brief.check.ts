import assert from 'node:assert/strict'
import { hundredths } from '../src/creators/rates.ts'

assert.equal(hundredths('1500'), 150000)
assert.equal(hundredths('1 500,5'), 150050)
assert.equal(hundredths('0.07'), 7)
assert.equal(hundredths('19.999'), null)
assert.equal(hundredths('-1'), null)
assert.equal(hundredths('1e3'), null)

console.log('creator rates: ok')
