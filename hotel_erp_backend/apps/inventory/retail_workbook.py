"""Convert a small, literal-value XLSX catalogue to the existing CSV import contract."""
import base64
import binascii
import csv
from datetime import date,datetime,time
import io
import math
from pathlib import PurePosixPath
from zipfile import BadZipFile,ZipFile,ZIP_DEFLATED,ZIP_STORED
from openpyxl import load_workbook

HEADERS=('sku','name','category_code','base_unit','selling_unit','barcodes','weighted','batch_tracking','expiry_tracking','retail_price','wholesale_price','wholesale_minimum','tax_category','tax_rate','effective_date','evidence')
MAX_ROWS=500
MAX_BYTES=1_000_000
MAX_EXPANDED=12_000_000
MAX_ENTRY=4_000_000
TEXT_IDENTITIES={'sku','category_code','barcodes'}

def workbook_to_csv(encoded):
    """No formulas, loose schemas, numeric identifiers, macros or external links."""
    try:
        content=base64.b64decode(encoded,validate=True)
    except (TypeError,ValueError,binascii.Error) as exc:
        raise ValueError('Invalid workbook encoding.') from exc
    if not 0<len(content)<=MAX_BYTES:
        raise ValueError('XLSX exceeds the 1 MB import limit.')
    try:
        with ZipFile(io.BytesIO(content)) as archive:
            entries=archive.infolist()
            if len(entries)>100 or sum(i.file_size for i in entries)>MAX_EXPANDED:
                raise ValueError('Workbook archive is too large or complex.')
            if len({i.filename for i in entries})!=len(entries):
                raise ValueError('Workbook has duplicate archive entries.')
            for i in entries:
                p=PurePosixPath(i.filename)
                name=i.filename.lower()
                if p.is_absolute() or '..' in p.parts or '\\' in i.filename or i.file_size>MAX_ENTRY or i.flag_bits&1 or i.compress_type not in (ZIP_STORED,ZIP_DEFLATED):
                    raise ValueError('Unsupported workbook archive structure.')
                if 'vbaproject' in name or 'externallinks/' in name or name.endswith('/connections.xml'):
                    raise ValueError('Macros and external links are not permitted.')
                if name.endswith(('.xml','.rels')):
                    data=archive.read(i)
                    # XLSX XML is UTF-8 or UTF-16; remove nulls when checking
                    # the declaration so DTDs cannot be hidden by encoding.
                    upper=data.replace(b'\x00',b'').upper()
                    if b'<!DOCTYPE' in upper or b'<!ENTITY' in upper:
                        raise ValueError('XML declarations are not permitted in workbooks.')
        w=load_workbook(io.BytesIO(content),read_only=True,data_only=False,keep_links=False)
    except ValueError:
        raise
    except (BadZipFile,OSError,KeyError,TypeError,RuntimeError) as exc:
        raise ValueError('Invalid or unsupported XLSX workbook.') from exc
    except Exception as exc:
        raise ValueError('Could not read XLSX workbook.') from exc
    try:
        if len(w.worksheets)!=1 or w.worksheets[0].sheet_state!='visible':
            raise ValueError('Use one visible worksheet with the supplied template.')
        ws=w.worksheets[0]
        if ws.max_column!=len(HEADERS) or ws.max_row is None or not 2<=ws.max_row<=MAX_ROWS+1:
            raise ValueError('Workbook must contain the exact template columns and 1–500 product rows.')
        rows=ws.iter_rows(min_row=1,max_row=ws.max_row,max_col=len(HEADERS))
        first=next(rows)
        if tuple(c.value for c in first)!=HEADERS or any(c.data_type=='f' for c in first):
            raise ValueError('Workbook headers must exactly match the provided template.')
        buf=io.StringIO(newline='')
        writer=csv.writer(buf)
        writer.writerow(HEADERS)
        blank=False;count=0
        for row in rows:
            if all(c.value is None for c in row):
                blank=True;continue
            if blank:raise ValueError('Do not leave empty rows between products.')
            values=[]
            for key,cell in zip(HEADERS,row):
                v=cell.value
                if cell.data_type in ('f','e'):
                    raise ValueError('Formulas and error cells are not allowed; paste literal values.')
                if v is None:v=''
                elif key in TEXT_IDENTITIES and not isinstance(v,str):
                    raise ValueError(key+' must be stored as text to preserve leading zeros.')
                elif isinstance(v,datetime):
                    if key!='effective_date' or v.time()!=time(0):raise ValueError('Use a date without a time in effective_date.')
                    v=v.date().isoformat()
                elif isinstance(v,date):
                    if key!='effective_date':raise ValueError('Dates are permitted only in effective_date.')
                    v=v.isoformat()
                elif isinstance(v,bool):v='true' if v else 'false'
                elif isinstance(v,float):
                    if not math.isfinite(v):raise ValueError('Invalid numeric value.')
                    v=str(v)
                elif not isinstance(v,(str,int)):raise ValueError('Unsupported workbook cell value.')
                values.append(v)
            writer.writerow(values);count+=1
        if not count:raise ValueError('No product rows.')
        text=buf.getvalue()
        if len(text)>MAX_BYTES:raise ValueError('Expanded catalogue exceeds 1 MB.')
        return text
    finally:
        w.close()
