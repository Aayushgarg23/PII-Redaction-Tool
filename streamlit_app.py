"""
streamlit_app.py

Thin web UI around redact.py - upload a .docx, get a redacted .docx
back. No new redaction logic lives here; it just calls redact_docx()
from redact.py, same as the CLI does.
"""

import os
import tempfile

import streamlit as st

from redact import redact_docx

st.set_page_config(page_title="PII Redaction Tool", page_icon="🔒")
st.title("🔒 PII Redaction Tool")
st.write(
    "Upload a `.docx` file. Names, emails, phone numbers, addresses, "
    "company names, SSN/PAN, credit card numbers, dates of birth and IP "
    "addresses are detected and replaced with fake-but-realistic values, "
    "and a redacted copy is generated for download."
)

redact_companies = st.checkbox("Also redact company names", value=True)

uploaded = st.file_uploader("Upload a .docx file", type=["docx"])

if uploaded is not None:
    with tempfile.TemporaryDirectory() as tmpdir:
        input_path = os.path.join(tmpdir, "input.docx")
        output_path = os.path.join(tmpdir, "redacted.docx")
        with open(input_path, "wb") as f:
            f.write(uploaded.getbuffer())

        with st.spinner("Redacting PII... this can take a minute or two for large documents."):
            stats = redact_docx(input_path, output_path, redact_companies=redact_companies)

        st.success(f"Done - {sum(stats.values())} PII instances redacted.")

        st.subheader("Redactions by type")
        for pii_type, count in sorted(stats.items(), key=lambda x: -x[1]):
            st.write(f"- **{pii_type}**: {count}")

        with open(output_path, "rb") as f:
            st.download_button(
                "Download redacted .docx",
                f,
                file_name=f"redacted_{uploaded.name}",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
else:
    st.info("Waiting for a .docx file to be uploaded.")
