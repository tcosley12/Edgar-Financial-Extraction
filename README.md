# EDGAR Intelligence

A Streamlit research terminal for SEC filings, with ticker/name/CIK lookup, archived filing histories, report-year filters, metadata CSV, original primary documents, extracted text and complete submissions, individual downloads and ZIP archives with manifests.

## Deploy on Streamlit Community Cloud
1. Create a GitHub repository and upload the contents of this folder, including `.streamlit/config.toml` and `.gitignore`.
2. At https://share.streamlit.io/ connect GitHub and create an app using the repository, `main` branch (or your actual branch), and `app.py` as the entrypoint.
3. In Advanced settings select Python 3.12 and add a secret named `SEC_USER_AGENT` with your actual organization/name and monitored contact email. The example below is not a real contact; replace it before deployment.
   ```toml
   SEC_USER_AGENT = "Your Organization contact@your-domain.example"
   ```
4. Deploy. Do not commit actual secrets to GitHub.

## Local execution
Python 3.12 recommended.
```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```
Enter your actual contact identity in the sidebar, or copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and edit it.

## Usage
Search JPM, BAC, GS, MS, WFC, or any company; select matches. Search additional companies using comma-separated numeric CIKs. Choose form types and year range; click Retrieve filings. Select reports in the results table or select all, choose format and prepare a ZIP. For individual downloads choose a filing and prepare the document. CSV metadata and ZIP manifests preserve accession numbers and source URLs.

## Coverage and limitations
- Public SEC EDGAR records only. Private companies and firms without 10-K filings are not covered; foreign issuers may use 20-F or 40-F instead. Older/unlisted issuers may require direct CIKs.
- Report year is the calendar year of reportDate, not necessarily the issuer's named fiscal year (filing-date fallback is flagged in CSV).
- Original primary HTML is not a self-contained website; external assets/exhibits may be missing. Complete submission TXT is the SEC's raw submission, including embedded document records, not a rendered PDF. Extracted text is heuristic and can lose table structure. No native PDF conversion is included.
- SEC fair access: four request starts per second per process, with backoff and caching. Shared cloud IPs or multiple app instances can still be throttled or blocked; do not circumvent SEC restrictions. For a large institutional deployment use a centralized limiter/cache. Try local execution if cloud egress is blocked.
- Up to 15 companies per search, 50 reports per archive, 35 MiB per document, 100 MiB uncompressed batch. Failed reports are listed in the ZIP manifest. Large archives consume server memory; choose smaller batches.
- This is not an SEC-affiliated service. No paid API key is needed for public data.

## Sources
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- https://www.sec.gov/about/developer-resources
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy

## Tests
`python -m unittest discover -s tests -v` runs offline fixture tests. Live SEC connectivity and Streamlit Cloud deployment require your configured contact identity and network access.
