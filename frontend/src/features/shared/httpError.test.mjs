import test from 'node:test'
import assert from 'node:assert/strict'
import { ApiHttpError, isUnauthorizedError, explainReadFailure, explainValidation, explainApiFailure } from './httpError.ts'

test('only authenticated HTTP 401 responses invalidate the current session', () => {
  assert.equal(isUnauthorizedError(new ApiHttpError('Invalid token.', 401)), true)
  assert.equal(isUnauthorizedError(new ApiHttpError('Permission denied.', 403)), false)
  assert.equal(isUnauthorizedError(new Error('Invalid token.')), false)
})

test('failed reads explain missing role permissions and safe recovery', () => {
  assert.match(explainReadFailure('expenses', 403), /assigned role/)
  assert.match(explainReadFailure('supplier-payments', 403), /permissions/)
  assert.match(explainReadFailure('grns', 500), /records have not been changed/)
  assert.match(explainReadFailure('notifications', 401), /sign in again/i)
})

test('row-specific CSV, non-field errors and duplicate details remain understandable', () => {
  assert.match(explainValidation({errors:[{row:7,error:{branch:['This field may not be null.'],supplier:['Invalid pk "123" - object does not exist.']}}]}), /Row 7 · Branch: select a branch/)
  assert.match(explainValidation({errors:[{row:7,error:{supplier:['Invalid pk "123" - object does not exist.']}}]}), /Row 7 · Supplier: select an available record/)
  assert.match(explainValidation({detail:'branch: This field cannot be null.'}), /confirm your branch assignment/)
  assert.match(explainValidation('branch: This field cannot be null.'), /confirm your branch assignment/)
  assert.equal(explainValidation({detail:'duplicate key value violates unique constraint name_of_private_constraint'}),'A matching record already exists. Check the existing record before trying again.')
  assert.equal(explainValidation({detail:'FOREIGN KEY constraint failed: internal_table'},'Check the record.'),'Check the record.')
  assert.match(explainValidation({non_field_errors:['The fields branch, name must make a unique set.']}), /already exists \(Branch, Name\)/)
  assert.equal(explainValidation({__all__:['A locked GRN cannot be changed.']}), 'A locked GRN cannot be changed.')
  assert.match(explainApiFailure({detail:'The GRN is locked.',blockers:['An accounting period is closed.']},400,'fallback'), /The GRN is locked.\nAn accounting period is closed./)
})

test('technical responses are not rendered; unknown mutation outcomes and sessions remain actionable', () => {
  assert.equal(explainApiFailure({detail:'Traceback (most recent call last): sensitive',debug:'password=test'},500,'fallback',{mutation:true,requestId:'test-123'}),'The server could not confirm this action. Check the original record before retrying. Support reference: test-123.')
  assert.equal(explainValidation({traceback:'sensitive',detail:'<html>traceback</html>'}, 'Go back to the record.'),'Go back to the record.')
  assert.match(explainApiFailure(null,401,'fallback'),/session has expired.*Sign in again/)
  assert.match(explainApiFailure(null,403,'fallback'),/assigned role.*manager/)
  assert.match(explainApiFailure(null,409,'fallback'),/already been processed/)
  assert.match(explainApiFailure(null,423,'fallback'),/locked/)
  assert.match(explainApiFailure(null,429,'fallback'),/Wait a moment/)
})
