import { expect, it } from 'vitest'
import { masterDefinitions } from '../../src/pages/master/definitions'
import { masterSchema } from '../../src/pages/master/schemas'
const base = { active:true,party_id:'',contacts:[],addresses:[],supplier_ids:[],attribute_rows:[] }
it('validates unit quantity precision before saving',()=>{
  const schema=masterSchema(masterDefinitions.units,false)
  expect(schema.safeParse({...base,code:'EA',name:'Each',fractional:false,precision:'2'}).success).toBe(false)
  expect(schema.safeParse({...base,code:'KG',name:'Kilogram',fractional:true,precision:'3'}).success).toBe(true)
})
it('requires identity for a new party but permits a shared party role',()=>{
  const schema=masterSchema(masterDefinitions.customers,false)
  const data={...base,code:'',name:'',tax_id:'',credit_limit:'0',payment_terms_days:'30'}
  expect(schema.safeParse(data).success).toBe(false)
  expect(schema.safeParse({...data,party_id:'existing-id'}).success).toBe(true)
})
it('rejects negative opening amounts and excessive precision',()=>{
  const schema=masterSchema(masterDefinitions['opening-balances'],false)
  const data={...base,party_id:'2c7eeb4d-73c2-4b52-a5bd-33ba63831f62',role:'customer',reference:'OPEN1',accounting_date:'2026-01-01',amount:'10.00',currency:'PKR',account_id:'',offset_account_id:''}
  expect(schema.safeParse(data).success).toBe(true)
  for(const amount of ['-1','0','1.001','NaN']) expect(schema.safeParse({...data,amount}).success).toBe(false)
})
