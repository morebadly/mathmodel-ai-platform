'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
global.window={};
require('../enhancements.js');
const {compute,create}=window.MMModelPlugins;
const near=(actual,expected)=>assert.ok(Math.abs(actual-expected)<1e-10,actual+' vs '+expected);

test('statistics accept spreadsheet rows, decimal exponents and Chinese separators',()=>{
  const stats=compute('stats','1\t2\r\n3，4e0');
  assert.deepEqual(stats,{n:4,avg:2.5,median:2.5,sd:Math.sqrt(5/3),min:1,max:4});
  assert.equal(compute('stats','-2').sd,null);
  assert.equal(compute('stats','1e16 1 -1e16').avg,1/3);
});
test('a perfect negative fit and nearly equal large x coordinates',()=>{
  assert.deepEqual(compute('linear','1 4; 2 2; 3 0'),{n:3,slope:-2,intercept:6,r2:1});
  const fit=compute('linear','10000000000000000 1\n10000000000000002 3');
  assert.equal(fit.slope,1);
  assert.equal(fit.r2,1);
});
test('least squares fit with residuals and the constant response case',()=>{
  const fit=compute('linear','1 1\n2 2\n3 2');
  near(fit.slope,0.5);near(fit.intercept,2/3);near(fit.r2,0.75);
  assert.equal(compute('linear','1 0\n2 0').r2,null);
  assert.throws(()=>compute('linear','1 2;1 4'),/x/);
});
test('MAPE omits zero actuals but MAE and RMSE keep every observation',()=>{
  const r=compute('errors','0 1\n-2 -3\n8 6');
  near(r.mae,4/3);near(r.rmse,Math.sqrt(2));near(r.mape,37.5);
  assert.equal(r.skipped,1);
  assert.equal(compute('errors','0 0').mape,null);
});
test('TOPSIS supports cost criteria, zero columns and tied ranks',()=>{
  const {ranking}=compute('topsis','2 1 0;1 2 0;2 1 0','1 -1 1');
  assert.deepEqual(ranking,[{index:1,score:1,rank:1},{index:3,score:1,rank:1},{index:2,score:0,rank:3}]);
  const a=compute('topsis','3 4;4 3','1 2');
  near(a.ranking[0].score,2/3);
  assert.equal(a.ranking[0].index,1);
  near(compute('topsis','3 4;4 3').ranking[0].score,0.5);
});
test('TOPSIS rejects undefined rankings, invalid weights and nonrectangular data',()=>{
  for(const args of [['1 1;1 1'],['2 1;1 0','0 0'],['1 2;3 4','1'],['1 2 3;1 2'],['1 1;1 2','1 0']]){
    assert.throws(()=>compute('topsis',...args));
  }
});
test('missing cells, non-numeric data, extreme inputs and malformed pairs raise errors',()=>{
  for(const s of ['','\t','\t2','1,,2','1, ,2','1\t\t3','0x34','NaN','1e309','-1e-500','<b>1</b>']){
    assert.throws(()=>compute('stats',s));
  }
  assert.throws(()=>compute('errors','1 2\n3'));
  assert.throws(()=>compute('linear','1 2 3'));
});
test('toolbar only loads built-ins for this account and role, including with damaged storage',()=>{
  let account='a',role='student';
  const prefs=new Map([['mathmodel-plugins-v1:a:student','["linear","linear","<script>"]']]);
  global.localStorage={getItem:k=>prefs.get(k)};
  window.MM={storageBinding:()=>account};
  window.MMAcademicUI={system:x=>x};
  const app=create({space:()=>role});
  assert.equal(app.shortcuts().match(/data-plugin-run/g).length,1);
  assert.ok(!app.shortcuts().includes('<script>'));
  account='b';assert.equal(app.shortcuts(),'');
  account='a';role='mentor';assert.equal(app.shortcuts(),'');
  role='student';prefs.set('mathmodel-plugins-v1:a:student','bad');assert.equal(app.shortcuts(),'');
});
