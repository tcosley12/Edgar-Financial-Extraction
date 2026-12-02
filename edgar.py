"""Public SEC EDGAR client. No filing credentials required."""
import io
import re
import time
import threading
import zipfile
from urllib.parse import quote
import requests
import pandas as pd
from bs4 import BeautifulSoup

_LOCK = threading.Lock()
_LAST = 0.0
MAX_DOCUMENT = 35 * 1024**2
MAX_BATCH = 100 * 1024**2

class EdgarError(RuntimeError):
    pass

def fetch(url, agent, limit=MAX_DOCUMENT):
    global _LAST
    if not re.search(r'[^\s@]+@[^\s@]+\.[^\s@]+', agent):
        raise EdgarError('Configure a real SEC contact email in the User-Agent.')
    for attempt in range(3):
        try:
            with _LOCK:
                time.sleep(max(0, 0.25 - (time.monotonic() - _LAST)))
                _LAST = time.monotonic()
                response = requests.get(url, headers={'User-Agent': agent, 'Accept-Encoding': 'gzip, deflate'}, timeout=(10, 60), stream=True)
            with response as r:
                if r.status_code == 403:
                    raise EdgarError('SEC denied access (403). Verify your contact identity or try later/local deployment; cloud IPs may be restricted.')
                if r.status_code in (429, 500, 502, 503, 504):
                    if attempt == 2:
                        raise EdgarError(f'SEC temporarily unavailable ({r.status_code}). Try later.')
                    try:
                        delay = float(r.headers.get('Retry-After', 2**(attempt+1)))
                    except ValueError:
                        delay = 10
                    if delay > 30:
                        raise EdgarError('SEC requested a longer cooldown. Try later.')
                    time.sleep(max(2, delay))
                    continue
                r.raise_for_status()
                data = bytearray()
                for chunk in r.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise EdgarError('Document exceeds the configured size limit.')
                return bytes(data)
        except requests.RequestException as exc:
            if attempt == 2:
                raise EdgarError(f'SEC request failed: {exc}') from exc
            time.sleep(2**attempt)

def get_json(url, agent):
    import json
    return json.loads(fetch(url, agent))

def companies(agent):
    data = get_json('https://www.sec.gov/files/company_tickers.json', agent)
    return pd.DataFrame(data.values()).rename(columns={'cik_str':'cik','title':'name'})

def filing_rows(data, cik, name, ticker, forms, start, end):
    rows = []
    for i, form in enumerate(data.get('form', [])):
        def field(key):
            values = data.get(key, [])
            return str(values[i] or '') if i < len(values) else ''
        report = field('reportDate')
        filed = field('filingDate')
        year_date = report or filed
        if form not in forms or not year_date[:4].isdigit() or not start <= int(year_date[:4]) <= end:
            continue
        accession = field('accessionNumber')
        if not re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession):
            continue
        primary = field('primaryDocument')
        base = f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace("-", "")}/'
        rows.append(dict(company=name, ticker=ticker, cik=int(cik), form=form, fiscal_year=int(year_date[:4]), report_date=report, filing_date=filed, accession=accession, primary_document=primary, document_url=base+quote(primary, safe='/') if primary else base+accession+'.txt', index_url=base+accession+'-index.htm', submission_url=base+accession+'.txt', year_basis='report date' if report else 'filing date fallback'))
    return rows

def history(cik, agent, forms, start, end, ticker=''):
    root = 'https://data.sec.gov/submissions/'
    obj = get_json(root+f'CIK{int(cik):010d}.json', agent)
    filings = obj['filings']
    name = obj.get('name', str(cik))
    rows = filing_rows(filings['recent'], cik, name, ticker, forms, start, end)
    # Archive metadata describes filing dates, not fiscal years. Fetch all older
    # shards to avoid excluding delayed filings or amended historical reports.
    for shard in filings.get('files', []):
        if int(shard.get('filingTo','9999')[:4]) < start:
            continue
        data = get_json(root+quote(shard['name'], safe=''), agent)
        rows.extend(filing_rows(data, cik, name, ticker, forms, start, end))
    return rows

def clean_text(raw):
    soup = BeautifulSoup(raw, 'lxml')
    for tag in soup.find_all(['script','style','noscript','ix:hidden','ix:header']):
        tag.decompose()
    return '\n'.join(line.strip() for line in soup.get_text('\n').splitlines() if line.strip()).encode('utf-8')

def document(row, agent, fmt):
    if fmt == 'Complete submission (TXT)':
        return fetch(row['submission_url'], agent), 'txt'
    raw = fetch(row['document_url'], agent)
    if fmt == 'Extracted text (TXT)':
        return clean_text(raw), 'txt'
    ext = 'txt' if row['document_url'].lower().endswith('.txt') else 'html'
    return raw, ext

def filename(row, ext):
    label = re.sub(r'[^A-Za-z0-9_-]', '_', row['ticker'] or str(row['cik']))
    form = row['form'].replace('/', '-')
    return f'{label}_{row["fiscal_year"]}_{form}_{row["accession"]}.{ext}'

def bundle(rows, agent, fmt, progress=lambda i,n: None):
    out = io.BytesIO(); total = 0; manifest = []
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, row in enumerate(rows):
            entry = dict(row)
            try:
                raw, ext = document(row, agent, fmt)
                if total + len(raw) > MAX_BATCH:
                    raise EdgarError('Batch exceeds 100 MiB uncompressed limit.')
                name = filename(row, ext)
                z.writestr(name, raw); total += len(raw)
                entry.update(status='downloaded', filename=name, error='')
            except (EdgarError, ValueError) as exc:
                entry.update(status='failed', filename='', error=str(exc))
            manifest.append(entry)
            progress(i+1, len(rows))
        z.writestr('manifest.csv', pd.DataFrame(manifest).to_csv(index=False))
    return out.getvalue(), pd.DataFrame(manifest)
