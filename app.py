import os
from datetime import date
import pandas as pd
import streamlit as st
from edgar import companies, history, document, filename, bundle, EdgarError

st.set_page_config(page_title='EDGAR Intelligence', page_icon='🏛️', layout='wide')
st.title('EDGAR Intelligence')
st.caption('Corporate filings | SEC EDGAR research terminal')

@st.cache_data(ttl=86400, show_spinner=False)
def company_index(agent):
    return companies(agent)

@st.cache_data(ttl=3600, show_spinner=False)
def filings(cik, agent, forms, start, end, ticker):
    return history(cik, agent, forms, start, end, ticker)

try:
    agent = st.secrets.get('SEC_USER_AGENT', '')
except FileNotFoundError:
    agent = ''
agent = agent or os.getenv('SEC_USER_AGENT', '')
with st.sidebar:
    st.header('Research settings')
    if not agent:
        agent = st.text_input('SEC User-Agent (name and real email)', type='password', help='Use an organization or researcher name followed by a valid contact email.')
    else:
        st.success('SEC contact configured')
    forms = st.multiselect('Filing types', ['10-K','10-K/A','10-KT','20-F','40-F','10-Q','10-Q/A','8-K'], default=['10-K'])
    start, end = st.slider('Report year range', 1994, date.today().year, (2015, date.today().year))
    fmt = st.selectbox('Download format', ['Original document (HTML/TXT)', 'Extracted text (TXT)', 'Complete submission (TXT)'])
    st.caption('Requests are paced at up to four per second per app process. SEC access policies apply.')
if not agent:
    st.info('Configure SEC_USER_AGENT in Streamlit secrets or enter your contact identity in the sidebar.')
    st.stop()

st.subheader('Find companies')
q = st.text_input('Company name or ticker', placeholder='JPM, Bank of America, Apple…')
selected = []
if q.strip():
    try:
        index = company_index(agent)
        term = q.strip().casefold()
        matches = index[index['ticker'].str.casefold().str.contains(term, regex=False) | index['name'].str.casefold().str.contains(term, regex=False)] .copy()
        matches['exact'] = matches['ticker'].str.casefold().eq(term)
        matches = matches.sort_values(['exact','name'], ascending=[False, True]).head(50)
        options = {f'{r.ticker} — {r.name} (CIK {r.cik})': (int(r.cik), r.ticker) for r in matches.itertuples()}
        selected = [options[x] for x in st.multiselect('Select matching companies', list(options), max_selections=15)]
        if not options:
            st.info('No ticker-directory matches. Try a direct CIK below.')
    except (EdgarError, ValueError, KeyError) as exc:
        st.warning(str(exc))
manual = st.text_input('Additional SEC CIKs (comma separated)', help='Use CIKs for historical, unlisted or renamed companies not found in the ticker directory.')
if st.button('Retrieve filings', type='primary'):
    st.session_state.pop('results', None)
    st.session_state.pop('single', None)
    st.session_state.pop('zip', None)
    try:
        targets = dict(selected)
        for item in manual.split(','):
            if item.strip():
                if not item.strip().isdigit() or not 0 < int(item) < 10**10:
                    raise ValueError('CIKs must be positive integers of up to 10 digits.')
                targets.setdefault(int(item), '')
        if not targets or not forms or len(targets) > 15:
            raise ValueError('Select 1–15 companies and at least one form.')
        rows = []; errors = []
        with st.spinner('Retrieving SEC filing histories…'):
            for cik, ticker in targets.items():
                try:
                    rows.extend(filings(cik, agent, tuple(forms), start, end, ticker))
                except (EdgarError, ValueError, KeyError) as exc:
                    errors.append(f'CIK {cik}: {exc}')
        for error in errors:
            st.warning(error)
        if rows:
            st.session_state['results'] = pd.DataFrame(rows).drop_duplicates('accession').sort_values(['filing_date','company'], ascending=[False,True]).reset_index(drop=True)
            st.session_state['query_summary'] = f'{start}–{end} | {", ".join(forms)}'
            st.session_state['result_version'] = st.session_state.get('result_version',0)+1
        else:
            st.warning('No matching filings retrieved.')
    except ValueError as exc:
        st.error(str(exc))

if 'results' in st.session_state:
    df = st.session_state['results']
    st.subheader('Filing results')
    st.caption('Retrieved search: '+st.session_state['query_summary']+'. Change filters and retrieve again to refresh.')
    a,b,c = st.columns(3)
    a.metric('Companies', df.cik.nunique()); b.metric('Filings',len(df)); c.metric('Report years',df.fiscal_year.nunique())
    st.bar_chart(df.groupby('fiscal_year').size().rename('Filings'))
    view = df[['company','ticker','form','fiscal_year','report_date','filing_date','index_url','accession']].copy()
    view.insert(0,'Select',False)
    edited = st.data_editor(view, hide_index=True, use_container_width=True, disabled=[x for x in view.columns if x!='Select'], column_config={'index_url':st.column_config.LinkColumn('SEC filing', display_text='Open filing')}, key=f'grid_{st.session_state["result_version"]}')
    st.download_button('Export all metadata (CSV)', df.to_csv(index=False), 'edgar_metadata.csv','text/csv')
    st.subheader('Individual report')
    labels = {f'{r.company} | {r.form} | {r.report_date or r.filing_date} | {r.accession}':i for i,r in df.iterrows()}
    choice = st.selectbox('Choose a filing',list(labels))
    row = df.iloc[labels[choice]].to_dict()
    st.link_button('View original SEC filing', row['index_url'])
    if st.button('Prepare individual download'):
        st.session_state.pop('single',None)
        try:
            with st.spinner('Downloading SEC document…'):
                raw, ext = document(row,agent,fmt)
            st.session_state['single'] = (raw,filename(row,ext),row['accession'],fmt)
        except EdgarError as exc:
            st.error(str(exc))
    if 'single' in st.session_state:
        raw, name, acc, saved_fmt = st.session_state['single']
        if acc == row['accession'] and saved_fmt == fmt:
            st.download_button('Download report',raw,name,'text/html' if name.endswith('.html') else 'text/plain')
    st.subheader('Bulk download')
    all_rows = st.checkbox('Select all retrieved filings for ZIP')
    picked = df if all_rows else df[df.accession.isin(edited.loc[edited.Select,'accession'])]
    st.write(f'{len(picked)} selected · maximum 50 reports per archive')
    signature = (tuple(picked.accession),fmt)
    if st.button('Prepare ZIP archive', disabled=not 0<len(picked)<=50):
        st.session_state.pop('zip',None)
        bar = st.progress(0.0)
        raw, manifest = bundle(picked.to_dict('records'),agent,fmt,lambda i,n:bar.progress(i/n))
        st.session_state['zip']=(raw,manifest,signature)
    if 'zip' in st.session_state:
        raw, manifest, saved_signature = st.session_state['zip']
        if saved_signature == signature:
            count = int(manifest.status.eq('downloaded').sum())
            st.write(f'{count} of {len(manifest)} documents downloaded.')
            st.dataframe(manifest[['ticker','form','fiscal_year','status','error']],hide_index=True)
            st.download_button('Download ZIP and manifest',raw,'edgar_reports.zip','application/zip')

st.divider()
st.caption('Source: SEC EDGAR. Fiscal year is inferred from the report-date calendar year, or filing year when unavailable. Original documents may refer to separate exhibit and image files. This application is not affiliated with the SEC.')
