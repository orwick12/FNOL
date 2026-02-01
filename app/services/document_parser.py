"""Document parsing service for text and PDF files."""

import io
import logging
import re
from typing import Optional

from fastapi import UploadFile

logger = logging.getLogger(__name__)


class DocumentParser:
    """Parses FNOL documents from various formats."""

    def parse_text(self, content: str) -> str:
        """
        Parse and clean text content.

        Args:
            content: Raw text content

        Returns:
            Cleaned text content
        """
        if not content:
            return ""

        # Normalize line endings
        text = content.replace("\r\n", "\n").replace("\r", "\n")

        # Remove excessive whitespace while preserving paragraph structure
        lines = text.split("\n")
        cleaned_lines = []
        prev_empty = False

        for line in lines:
            # Strip trailing whitespace but preserve leading (indentation)
            line = line.rstrip()

            # Collapse multiple empty lines into one
            if not line.strip():
                if not prev_empty:
                    cleaned_lines.append("")
                    prev_empty = True
            else:
                cleaned_lines.append(line)
                prev_empty = False

        text = "\n".join(cleaned_lines).strip()

        # Remove any null bytes or other control characters (except newline/tab)
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)

        return text

    async def parse_pdf(self, file: UploadFile) -> str:
        """
        Extract text from a PDF file.

        Args:
            file: Uploaded PDF file

        Returns:
            Extracted text content
        """
        try:
            import pdfplumber

            # Read file content
            content = await file.read()
            pdf_file = io.BytesIO(content)

            text_parts = []

            with pdfplumber.open(pdf_file) as pdf:
                for page_num, page in enumerate(pdf.pages, 1):
                    try:
                        page_text = page.extract_text()
                        if page_text:
                            text_parts.append(page_text)
                    except Exception as e:
                        logger.warning(f"Error extracting text from page {page_num}: {e}")
                        continue

            if not text_parts:
                logger.warning("No text could be extracted from PDF")
                return ""

            # Join pages with double newline
            full_text = "\n\n".join(text_parts)

            # Clean the extracted text
            return self.parse_text(full_text)

        except Exception as e:
            logger.error(f"Error parsing PDF: {e}")
            raise ValueError(f"Failed to parse PDF: {str(e)}")

    def extract_policy_number(self, text: str) -> Optional[str]:
        """
        Attempt to extract a policy number from text.

        Args:
            text: Document text

        Returns:
            Extracted policy number or None
        """
        # Common policy number patterns
        patterns = [
            r"policy\s*(?:number|#|no\.?)?\s*[:\-]?\s*([A-Z]{2,4}[-\s]?\d{6,12})",
            r"policy\s*(?:number|#|no\.?)?\s*[:\-]?\s*(\d{8,12})",
            r"(?:pol|policy)[-\s]?(\d{6,12})",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1).strip()

        return None
