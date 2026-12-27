/** The property schemas of the catalog, one Zod object per component. Kept apart from the React code so tests can read them. */

import { CommonSchemas } from '@a2ui/web_core/v0_9'
import { z } from 'zod'

export const CATALOG_ID = 'https://github.com/wiresage/sagebox/genui/catalog/v1'

const C = CommonSchemas
const dynamicString = (what: string) => C.DynamicString.describe(`REF:#/$defs/DynamicString|${what}`)
const childList = C.ChildList.describe('REF:#/$defs/ChildList|The ids of the children, in order.')
const componentId = (what: string) => C.ComponentId.describe(`REF:#/$defs/ComponentId|${what}`)
const action = C.Action.describe('REF:#/$defs/Action')

const align = z.enum(['start', 'center', 'end', 'stretch'])

export const apis = {
  Text: {
    name: 'Text',
    schema: z.object({ text: dynamicString('The text.'), variant: z.enum(['h2', 'h3', 'body', 'caption']).default('body').optional() }).strict(),
  },
  Column: { name: 'Column', schema: z.object({ children: childList, align: align.default('stretch').optional() }).strict() },
  Row: {
    name: 'Row',
    schema: z
      .object({
        children: childList,
        align: align.default('center').optional(),
        justify: z.enum(['start', 'center', 'end', 'spaceBetween']).default('start').optional(),
      })
      .strict(),
  },
  Card: { name: 'Card', schema: z.object({ child: componentId('The content of the card.'), title: dynamicString('A heading.').optional() }).strict() },
  Modal: {
    name: 'Modal',
    schema: z
      .object({
        label: z.string(),
        title: z.string().optional(),
        child: componentId('The content of the dialog.'),
        open: z.boolean().default(false).optional(),
      })
      .strict(),
  },
  Divider: { name: 'Divider', schema: z.object({}).strict() },
  Button: {
    name: 'Button',
    schema: z
      .object({ child: componentId('The label, a Text.'), action, variant: z.enum(['primary', 'default']).default('default').optional() })
      .strict(),
  },
  TextField: {
    name: 'TextField',
    schema: z
      .object({
        label: dynamicString('The label.'),
        value: dynamicString('The value, bound to the data model.'),
        variant: z.enum(['shortText', 'number']).default('shortText').optional(),
        placeholder: z.string().optional(),
      })
      .strict(),
  },
  SelectField: {
    name: 'SelectField',
    schema: z
      .object({
        label: dynamicString('The label.'),
        value: dynamicString('The chosen value, bound to the data model.'),
        options: z.array(z.object({ label: z.string(), value: z.string() }).strict()),
      })
      .strict(),
  },
  StatCard: {
    name: 'StatCard',
    schema: z.object({ label: dynamicString('The label.'), value: dynamicString('The value.'), hint: dynamicString('A hint.').optional() }).strict(),
  },
  LineChart: {
    name: 'LineChart',
    schema: z
      .object({
        title: z.string().optional(),
        source: z.object({ feed: z.literal('interface-traffic'), router: z.string(), interface: z.string() }).strict(),
        height: z.number().default(200).optional(),
      })
      .strict(),
  },
  DataTable: {
    name: 'DataTable',
    schema: z
      .object({
        title: z.string().optional(),
        editable: z.boolean().default(false).optional(),
        source: z.object({ feed: z.literal('table'), router: z.string(), table: z.string() }).strict().optional(),
        columns: z.array(z.string()).optional(),
        rows: z.array(z.array(z.union([z.string(), z.number(), z.boolean()]))).optional(),
      })
      .strict(),
  },
  Details: {
    name: 'Details',
    schema: z
      .object({
        title: z.string().optional(),
        items: z.array(z.object({ label: z.string(), value: C.DynamicValue.describe('REF:#/$defs/DynamicValue|The value.') }).strict()).min(1).max(60),
      })
      .strict(),
  },
  CodeBlock: {
    name: 'CodeBlock',
    schema: z.object({ code: z.string(), language: z.enum(['routeros', 'text']).default('routeros').optional() }).strict(),
  },
}
