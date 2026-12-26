# Namkeen WMS | Local control tower

Run Start-WMS.cmd on Windows with Python 3.10 or newer installed and on PATH.
Alternatively run python server.py --open. No packages or internet connection are needed.
Keep the console open while using the app. Ctrl+C stops it. Reopen the launcher after reboot.
The default address is http://localhost:3000/dashboard. If that port is busy, use the address printed in the console.

The project copy retains the original administrator. Change the old demo password under Account.
The portable ZIP contains no database or credentials. Extract it into a new folder and create an administrator on first launch.
Never overwrite an existing warehouse.db when installing or updating. This build is for one local administrator.

## First run

1. Add products and suppliers. Product CSV import accepts pasted text with header sku,name,category,price,minimum.
2. Record physical opening stock by batch, bin and expiry, or receive a purchase order. Do not record the same goods twice.
3. Use Production for a single input lot and output lot. Use Bin transfers for movements and Stock corrections for counted differences.
4. Add a customer or distributor. Save a sales order to reserve stock. Ship to deduct stock. Track shipment and delivery separately.
5. Record returns against a shipment. Returned stock stays on hold until released. Account for financial credits separately.
6. Record payments against orders. View Reports for balances and Download all records for an operational JSON export.

## Verification and backups

Run python -B -m unittest -v in this folder. Tests use temporary databases only.
For a full backup stop WMS and copy warehouse.db to secure storage. The JSON export excludes login data.
Posted movements remain in history. Remove is limited to unlinked records and eligible orders.
Units are kilograms and INR. Browser printing and physical scan quality require local testing.

