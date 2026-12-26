# Business Reports

Use the local app on the Windows account that owns the records. Start the updated Python server from WarehouseManagement with `python -B server.py`, sign in at http://localhost:3000 and select **Business Reports**. The financial journal is available on this machine through the Python server. Static hosting, LAN clients and offline browser storage do not provide this journal. The local server has no separate financial user permissions. Use a trusted computer.

## Daily Bills

Open **Daily Bills** from the sidebar. Use **+ Purchase bill** or **+ Sales bill** without creating an order. The Purchasing and Dispatch pages also provide shortcuts. The customer directory has 72 supplied names from customers.txt plus existing customers and saved contacts. Search by part of a name or location, such as Shada. Use **+ Customer** to save a new contact. Phone and address are editable. Keep the customer name consistent across bills and collections.

1. Enter one bill number, party and date. Add all items with the unit, quantity, price per unit before tax, discount in rupees and GST percentage. For a box or packet, enter the grams in one unit. Direct cost is for the whole sale line. Purchases entered here represent received goods.
2. Enter the amount paid or collected now. Leave it blank for credit. Use **Pay in full** for immediate settlement. Payments apply in item order until exhausted. Use **View bill** to pay or collect against the remaining balance, or **Payments / returns** for a specific line.
3. Choose **Upload photos / PDF** for JPEG, PNG or PDF, up to 12 MB each and 35 MB combined per save. **Take photo** uses a camera on supported browsers and devices. The accounts server accepts local connections only. To use a phone photo, transfer it to the PC first.
4. **Scan photo** uses Windows OCR locally with a compressed image. It suggests the bill number, matching party, date if blank and simple item rows. Review all values, units, tax and totals manually. Handwritten bills and complex layouts may need manual entry. PDFs can be stored as proof. OCR is for images.
5. Save a draft without proof or attach proof and post. **Save & add another** clears the form after posting. Drafts stay out of reports. Use **Missing proof** to attach files to older entries, including expenses and labour. Replacing proof preserves previous files. Backups include original files, previous versions, drafts and contact edits. Keep customers.txt with the app.
6. The optional inventory checkbox records a signed movement in **Stock movements** and the Inventory page. Movements include returns and exclude reversed lines. These figures remain separate from legacy stock counts. Leave the box clear if you have already recorded a warehouse movement.

## Previous warehouse records

1. Choose a starting date. Enter unpaid earlier invoices as Opening due or Opening payable. Avoid entering the same debt again as a sale or purchase.
2. Use **Review warehouse entries** to check dispatch orders, purchase orders, goods receipts, approved expenses and attendance. Older records can have sample names, estimated values and relative dates. Confirm actual dates and amounts. Skip examples. One source ID can be posted once until reversed.
3. Review imports one line at a time. For a new multi-item invoice, use Daily Bills once. The journal generates individual references for later items. Avoid importing any order already entered as a bill.
4. Open an entry by its number to post a payment, receipt of goods or return. Record receipts and payments on the actual payment date. A return uses the original unit and proportional net price and tax. Record any refund required on a settled bill when the money changes hands.
5. Use Advance for a customer deposit or Wage advance for money paid to a worker. Apply it to the same party's bill later. Use the same spelling of the party name. Applying a deposit changes the balance without moving cash a second time.
6. Record salaries, contract work, hours and wages through Labour. Use either verified attendance or an existing wage expense for each shift. Do not also post those wages in Expenses. Use Production to record finished output in kg for the labour per kg calculation. Journal entries leave physical inventory and dispatch status unchanged.

## Read the figures

Net selling rate divides sales less discounts and returns, excluding GST, by net kg. The purchase rate excludes litres and pieces from kg calculations. Balances include transactions through the selected end date. Collections include advances received. Cash flow includes refunds and amounts paid immediately. Monthly totals use transaction dates.

Profit subtracts direct cost of goods sold and period expenses from net sales. Exclude costs already posted as expenses from direct cost. Purchases are shown separately because unsold inventory is not automatically a cost of sales. Missing sale costs leave the result incomplete. The report does not value stock or file taxes.

**History** retains reversed entries. Reverse dependent transactions first and enter the correct replacement. Reversals restate historical reports. Excel exports the current filtered tables. Use Print / PDF to save a report or receipt from the browser print dialog.

## Backups and tests

Use **Backup** to save the complete journal including attachments. Store it privately. The working journal is `%USERPROFILE%\.namkeen-wms\accounts.sqlite3` and is shared by copies of this app run by that Windows user. Back up `warehouse.db` separately. To restore, stop the server, preserve both current files, and put the chosen journal backup in the accounts.sqlite3 location before restarting.

Run `python -B -m unittest -v test_books test_billing` with Python 3.11+ and Node installed. The tests use temporary databases.
