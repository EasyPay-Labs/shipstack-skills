# Adapter Pattern — Prod/Stage Environment Isolation

## When to use

When entry points call external APIs (payment gateway, messaging, third-party
services) and you need:
- Stage environment that never touches real APIs
- Harness enforcement that catches violations automatically
- New endpoints that automatically get correct integrations

## Architecture

```
Entry Point (app/buy_item.ts)
  │
  ├── authenticate(init_data) → { uid, schema, isStage }
  │     stage_secret → app_stage
  │     HMAC         → app
  │
  ├── createRuntime(auth) → { payments, fulfillment, notify }
  │     isStage=true  → stage adapters (mocks)
  │     isStage=false → prod adapters (real APIs)
  │
  └── rt.payments.createInvoice(...)  // adapter handles prod vs stage
```

## File Structure

```
src/
├── integrations/
│   ├── types.ts              # Adapter interfaces (shared contract)
│   ├── payments_prod.ts      # Real payment gateway API
│   ├── payments_stage.ts     # Mock invoice URL
│   ├── fulfillment_prod.ts   # Real fulfillment service
│   ├── fulfillment_stage.ts  # No API calls, DB-cached status
│   ├── notify_prod.ts        # Real messaging API
│   └── notify_stage.ts       # Mock / no-op
├── utils/
│   ├── stage_auth.ts         # Unified auth (HMAC or stage_secret)
│   ├── runtime.ts            # Factory: auth → adapter selection
│   └── entry_helpers.ts      # withErrorHandling() boundary
```

## Adapter Interface Example

```typescript
// integrations/types.ts
export interface PaymentsAdapter {
  createInvoice(itemName: string, itemId: number, uid: number, priceCents: number):
    Promise<{ invoice_url: string }>;
}
```

## Prod Adapter (has permission for external APIs)

```typescript
// integrations/payments_prod.ts
export const prodPayments: PaymentsAdapter = {
  async createInvoice(itemName, itemId, uid, priceCents) {
    const gw = await getSecret("payment_gateway");
    const resp = await fetch(`${gw.base_url}/invoices`, {
      method: "POST",
      headers: { Authorization: `Bearer ${gw.token}` },
      body: JSON.stringify({ itemName, itemId, uid, priceCents }),
    }).then(r => r.json());
    return { invoice_url: resp.url };
  },
};
```

## Stage Adapter (no external calls)

```typescript
// integrations/payments_stage.ts
export const stagePayments: PaymentsAdapter = {
  async createInvoice(itemName, itemId, _uid, _priceCents) {
    return { invoice_url: `https://example.test/stage-mock-invoice-${itemId}` };
  },
};
```

## Runtime Factory

```typescript
// utils/runtime.ts
export function createRuntime(auth: AuthResult): Runtime {
  return auth.isStage
    ? { schema: auth.schema, payments: stagePayments, fulfillment: stageFulfillment, notify: stageNotify }
    : { schema: auth.schema, payments: prodPayments, fulfillment: prodFulfillment, notify: prodNotify };
}
```

## Entry Point (zero if-isStage)

```typescript
export async function main(init_data: string, item_id: number) {
  const auth = await authenticate(init_data);
  const rt = createRuntime(auth);
  return withErrorHandling({ schema: rt.schema, uid: auth.uid, entryName: "buy_item" }, async (client) => {
    // ... pure DB reads + logic ...
    const { invoice_url } = await rt.payments.createInvoice(...);
    return { success: true, invoice_url };
  });
}
```

## Harness Rules (validate_layers)

```typescript
// Entry points must NOT:
/getSecret\(["']payment_gateway["']\)/     // direct gateway token
/getSecret\(["']external_api["']\)/         // direct API key
/fetch\(.*\$\{.*base_url/                    // direct external API call

// Stage adapters must NOT:
/fetch\(/                                     // any external call
/_prod/                                       // import prod adapters
/getSecret\(/                                 // access secrets
```

## DRY Boundary

- Business rules: ONE place (logic/)
- Infrastructure implementations: separate per environment (adapters)
- If tomorrow a business rule changes → change one logic file
- If tomorrow an external API changes → change one prod adapter

Adapters contain ONLY integration glue, NEVER business logic.

## Isolation Criterion

A new endpoint cannot:
1. Accidentally call a real external API from stage (harness catches)
2. Bypass shared auth (harness catches)
3. Access a gateway token directly (harness catches)
