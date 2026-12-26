from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import simpleSplit
from reportlab.lib.colors import HexColor
c=Canvas('WMS-Verification.pdf',pagesize=(595,842))
c.setTitle('Namkeen WMS | Verification report')
ink='#12343D';green='#006657';gray='#45616B'
def line(x,y,t,size=11,color=ink,b=False):
 c.setFillColor(HexColor(color));c.setFont('Helvetica-Bold' if b else 'Helvetica',size);c.drawString(x,842-y,t)
def para(x,y,t,w=505):
 for s in simpleSplit(t,'Helvetica',11,w):
  line(x,y,s,11,gray);y+=15
 return y
def page(n,title):
 c.setFillColor(HexColor(ink));c.rect(0,723,595,119,fill=1,stroke=0)
 line(42,39,'NAMKEEN WMS     /     LOCAL CONTROL TOWER',10,'#89DFCA',True)
 line(42,84,title,25,'#FFFFFF',True)
 line(42,811,'19 DEC 2026     /     LOCAL PYTHON + SQLITE BUILD',9,gray,True)
 line(515,811,str(n)+'   /   2',9,gray,True)
def section(y,t,body):
 line(42,y,t,14,green,True)
 return para(42,y+21,body)+21
page(1,'Warehouse verification report')
for x,n,t in [(42,'9 / 9','HTTP tests passed'),(219,'86','GET targets checked'),(397,'0','Business records')]:
 line(x,166,n,25,green,True);line(x,185,t,11,gray)
y=section(226,'What changed','All 54 original SQLite rows matched the startup examples. The project now starts with a blank operational database and the original administrator. The source and previous database were backed up locally before cleanup. Tests run in separate temporary databases.')
y=section(y,'What the checks establish','The suite passed in the project and again after extracting the portable package. It requested 28 pages, checked 25 CSV endpoints and submitted forms over HTTP. It checked stored values, validation errors, redirects, link targets and the audit history.')
y=section(y,'Coverage limits','The in-app browser timed out on localhost. Screen layout, mouse clicks, print dialogs, physical labels and scanner accuracy remain unverified. This is a local single-administrator build. It has no always-on hosting, external integrations or background service.')
y=section(y,'Scope of the rebuild','The former storefront, AI assistant, predictions, simulated integrations and demo launcher were removed. The new interface consolidates actions into record forms. It does not reproduce every legacy control. One production entry consumes one input lot. Payments use order totals and returns do not create automatic credit notes.')
y=section(y,'Start with your own records','On Windows, extract the ZIP and open Start-WMS.cmd with Python 3.10 or newer. Keep the console open. Create an administrator on a fresh install. In the original project, use the existing login and change the old password under Account. Add products, then enter opening stock or receive an order.')
assert y<805,y
c.showPage()
page(2,'Test evidence and acceptance checks')
items=[
('Blank warehouse','All 28 navigation pages responded. CSV downloads contained headers only. Opening pages created no business records. Direct database and environment file requests were rejected.'),
('Access and stale forms','Wrong password and invalid form token rejected. Password update invalidated the session. Old form submissions failed after another save. Sign-out blocked export access.'),
('Records and editing','Saved and edited staff, attendance, suppliers, products, company details and other editable records. Duplicate attendance was refused. Completing maintenance updated its status.'),
('Purchase through returns','Received 6 + 4 kg against a 10 kg purchase. A 5 kg receipt after the first 6 kg was refused. Production consumed 6 kg and yielded 5 kg. A 2 kg hold blocked a 4 kg sale until release. Shipping left 1 kg. Returning and releasing 1 kg restored 2 kg available.'),
('Expiry and cancellation','Expired stock triggered an alert and could not be dispatched. Cancelling a reservation restored 2.5 kg of available stock.'),
('Import and persistence','A duplicate SKU rolled back the entire CSV import. A valid record survived reopening the database. The export neutralized a formula-like value and the label page generated SVG.'),
('Navigation and downloads','Followed 86 distinct GET addresses across navigation, creation, editing, removal and downloads. Checked search responses and the JSON export record count.'),
('Concurrent submission','Two simultaneous submissions of the same form produced one accepted change and one rejection. Only one record was stored.'),
('Removal and validation','Confirmed eligible deletions and prevented removal of a referenced product. Negative opening stock was rejected. Stock transfers, corrections and overpayment checks also passed.')]
y=147
for i,(t,body) in enumerate(items,1):
 line(42,y,str(i).zfill(2),10,green,True);line(71,y,t,12,ink,True);line(511,y,'PASS',9,green,True)
 y=para(71,y+16,body,480)+12
print(y)
assert y<797
line(42,787,'Repeat from the extracted folder with python -B -m unittest -v',10,green,True)
c.save()
