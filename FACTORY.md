# Factory and collections

Start the updated desktop server from WarehouseManagement with `python -B server.py`. Open **Factory & Collections** on the local dashboard. The existing retail customer list is shared with Daily Bills. Retailers order before delivery. Buying materials from vendors remains in Purchasing.

## Follow one order

1. In **New order**, select the retailer, route and date. Add one or more products, actual grams per packet, standard carton size, total packets and agreed price per kg. The last product configuration is a suggestion. Check it before sending.
2. In **Production**, accept, start, then start packing. Set a batch and actual packet counts per carton. For example, enter 20 packets at 450 g for 9 kg. To split a run, pack identical cartons first and enter any remainder separately. To make a mixed carton, enter counts for multiple products on the same order. Production posts the packed weight to Business Reports once. Do not enter that output again manually.
3. **Cartons** prints unique Code 128 labels. A reprint uses the same number. The print count tracks requests, including cancelled print dialogs. Test a single label with the selected printer and scanner before a full run. A 100 × 75 mm or larger sample label is a starting point. Test the longest mixed product description. The staff service uses ReportLab for the barcode. The desktop also supports the existing browser library.
4. **Shipments** lets you choose multiple retailers and individual ready cartons. Choose a vehicle, driver and route. Each planned carton must scan once before departure. USB keyboard scanners, manual IDs and compatible browser cameras are supported. Use Unload to undo a loading scan. Make another trip for remaining cartons.
5. Confirm each customer stop separately. Only mark a stop delivered if all its cartons are accepted. For an entirely refused stop use **Return to factory** when the goods are back, with a reason. This places them on hold. For a partial stop, enter the exact refused carton IDs and a reason under Partial delivery. Accepted cartons become a bill draft. Refused cartons enter inspection hold.
6. **Daily Bills → Drafts** has one bill per confirmed delivery stop. Confirm the actual reference, proof, cost, tax and discounts. Delivered customer, quantities, rates, date and stock flag are fixed. Only enter payments received now. The bill remains unposted until reviewed. Do not create a separate direct bill for the same shipment.
7. In **Daily close**, check packed, departed, delivered, pending bills, rates, expenses and operating result. On-hand, in-transit, return hold and pending drafts show current status. Compare today's on-site tracked cartons by scanning the full ID list. Explain any discrepancy and check the missing and extra IDs. These counts cover new tracked cartons only. They do not migrate historical stock, subtract raw materials, handle loose stock, or update old warehouse counts. Do not interpret an unposted delivery as zero-value revenue.

## Retailer collections without invoice numbers

Use **Factory & Collections → Collections** from the sales or owner account. Select the retailer, date, payment mode and amount. Add the bank reference or cash note. This generates a single receipt. Apply money to the oldest outstanding bills and opening dues first, with posting order as the tie-breaker. Show unpaid amounts and carry excess money as credit. Posting a new Daily Bills sale automatically uses available account credit. Use **Match credit** for subsequently entered opening dues. Existing bill-specific payments and manually managed advances remain available in Business Reports.

Example with ₹500 outstanding and ₹700 collected. Outstanding becomes zero and ₹200 remains as credit. A new ₹450 credit sale leaves ₹250 due. The sale does not generate additional cash.

For accounting compatibility, the original receipt uses an Advance journal row. The Apply advance rows represent allocations only. In Business Reports → Ledger review the running customer balance. To correct a mistaken receipt reverse its linked allocations before reversing the receipt. Record the correct amount and match remaining credit. Do not duplicate old payments or opening balances. Match using the exact saved customer name.

In **Cash handover** count cash received through these account receipts only. The owner or accounts user sees the total across staff. Enter actual cash and explain a difference. Separate cash paid directly on bills, supplier payments and expenses appear in the wider cash flow report. Staff pages only show receipts entered under their own sales identity. The count records a comparison and does not write off a shortage.

## Staff page and mobile internet

The app includes a dedicated staff service. The desktop server and private accounts APIs should stay off the public internet. The staff service requires a connection. It does not queue offline submissions. The desktop and staff processes must run as the same Windows user to share the local database.

Create individual staff keys from the project directory. Replace the example names. The command displays a new key once. Deliver it privately. Issuing a new key for the same name revokes the old one.

```powershell
python -B staff.py --issue Sales --name "Sales 1"
python -B staff.py --issue Production --name "Production 1"
python -B staff.py --issue Dispatch --name "Dispatch 1"
python -B staff.py --issue Accounts --name "Accounts 1"
python -B staff.py
```

The default listener serves http://127.0.0.1:3040 on the factory PC only. For Wi-Fi and mobile data, configure a private HTTPS gateway with a trusted certificate reaching only that listener. Alternatively, bind the staff service to the machine's private network address with `--host`, `--cert` and `--key` using a trusted TLS certificate and a private connection for the phones. No gateway, credentials, external address or phone connections have been provisioned. Test from a real phone over each network before rollout. Do not forward the desktop server port.

Use `python -B staff.py --revoke --name "Sales 1"` when access is no longer required. Sales can see retailer balances and their own orders and receipts. Production and dispatch can see packing and trip data. Only the desktop owner gets the full journal on the factory page. The board checks for updates every 15 seconds while idle. Refresh before editing after another employee saves. Check Activity before re-entering a transaction after any uncertain network response.

The accounts backup includes factory orders, cartons, trips, photos, receipts, counts and events. Staff key hashes live separately in the Windows user's .namkeen-wms directory. Back up the warehouse database separately. To verify without writing to operating data run `python -B -m unittest test_factory test_billing test_books`.

## Daily factory controls

### Batches and reservations

1. Enter purchases in Daily Bills as received. The **Batches** tab reads the posted purchase lines, subtracting supplier returns and previous usage. Verify that the historical balance represents material still physically available. Older consumption outside the app is not inferred.
2. For existing finished goods, record the physical opening quantity in kg, its total direct value, unique batch and expiry once. For new production, record actual usable output, waste, ingredient and packaging usage against the exact purchase lines. A purchase price includes its discount and excludes GST for costing. The app rejects consumption above the received balance.
3. Labour and overhead on a batch are allocations of expenses already recorded in the journal. They show full manufacturing cost per kg. Sales cost uses only consumed materials and packaging, so the journal deducts wages and overhead once. Do not enter the same purchased material as a separate expense.
4. Accept the retailer order. Under Production, reserve packet quantities by batch using the exact product name. You can split demand across batches. Release unused reservations before reassigning them. Reserved quantity remains physically on hand until packing. Packing consumes reserved grams, using the earliest expiry among selected batches, and carries cost into the delivery draft.
5. For products without any recorded batch, the old manual packing and cost path remains available. Confirm each product name to avoid accidental duplicates. Once a product has tracked stock, every packing run for that product needs enough reserved stock. Never record the same output again in Business Reports.

### Returns, cash and closing

- Use Shipments for refused stops or refused cartons before billing. Under Returns, use the delivered carton for a posted factory bill. Money already paid becomes retailer credit unless you select Refund for money actually returned to the retailer. A credit is excluded from cash receipts. Earlier bills without carton links and loose returns still use Business Reports. Do not enter the same return in both places.
- Released goods require an inspection reason and valid expiry. They become a separate RT batch for repacking. Scrapped stock records a noncash loss. A returned carton can create one replacement order using its original packet quantities and prices. It follows normal production, delivery and billing.
- Choose a trip on account collections to track driver cash. Count cash by trip and then the entire daily account collection total, including independent visits. Explain variances. Bill-specific payments are shown in the financial journal and are excluded from these handover counts.
- The owner compares today's tracked cartons, reviews outstanding deliveries and costs, then selects Approve and lock day. Closing requires a current physical count, cash reconciliation, trip handovers where applicable, posted shipment drafts, resolved transit and costed sales for the day. Variances require explanations. A closed date protects factory and journal postings through that date. The owner can reopen the latest closed date with a reason, then make corrections and close again. This lock does not freeze photos, contact edits, drafts or the separate legacy warehouse screens.
- Start with one product and compare the signed delivery, original bill, actual cash and counted stock before wider use. Use Business Reports → Backup to keep a local copy of the journal and factory state.

### Mobile readiness without activation

Run the following check in the project directory. It does not start a listener, change staff keys, connect to a gateway or open a firewall port.

```powershell
python -B staff.py --check
```

The default backend is 127.0.0.1 port 3040. When an approved private gateway is available, point only its authenticated HTTPS staff hostname to that loopback service. Keep the desktop server off that gateway. For a direct private TLS deployment, validate the provided certificate and key first with the optional --check --cert and --key arguments. Store private keys outside the app and web directories. On activation verify sign-in, order submission, viewing a receipt and sign-out from a real phone on both networks. No live network endpoint is included.

### Validation

Run `python -B -m unittest test_factory test_billing test_books test_operations` for isolated database checks.
