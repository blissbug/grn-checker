# Sample documents for manual testing

These are copies of representative fixture pairs for uploading through the UI or CLI.
You can also use the **Try a sample** picker in the app; all 24 pairs are available there, with a one-click suggested first try.

For a quick first check, use the suggested sample `pair_04_pack_conversion` ("Cartons vs pieces (needs approval)") or open the picker and choose any scenario by its plain-language name.

| Pair | Invoice PDF | GRN PDF | Expected summary |
| --- | --- | --- | --- |
| `pair_01_exact` | `invoice_51109303.pdf` | `pair_01_exact_grn.pdf` | Matched 4, Short 0, Over-received 0, Needs review 0, Not on GRN 0 |
| `pair_02_shortage` | `invoice_51109304.pdf` | `pair_02_shortage_grn.pdf` | Matched 3, Short 3, Over-received 0, Needs review 0, Not on GRN 0 |
| `pair_04_pack_conversion` | `invoice_51109305.pdf` | `pair_04_pack_conversion_grn.pdf` | Matched 2, Short 1, Over-received 1, Needs review 2, Not on GRN 0 |
| `pair_14_blank_and_zero` | `invoice_51109304.pdf` | `pair_14_blank_and_zero_grn.pdf` | Matched 3, Short 2, Over-received 0, Needs review 1, Not on GRN 0 |
| `pair_23_classic_review_mix` | `invoice_51109302.pdf` | `pair_23_classic_review_mix_grn.pdf` | Matched 2, Short 3, Over-received 1, Needs review 0, Not on GRN 0 |

## Suggested manual upload order
1. `pair_01_exact` - clean multi-item receipt, all matched.
2. `pair_02_shortage` - shortages and accepted/rejected quantities.
3. `pair_04_pack_conversion` - pack conversion proposal, confirmation, unknown pack size, over-receipt, multi-page.
4. `pair_14_blank_and_zero` - blank GRN quantity routes to Needs review; printed zero stays zero.
5. `pair_23_classic_review_mix` - classic table layout with mixed shortages and over-receipt.

Upload the invoice PDF in the Invoice drop zone and the matching GRN PDF in the GRN drop zone. These copies match the fixture pairs; the full set remains under `fixtures/`.
