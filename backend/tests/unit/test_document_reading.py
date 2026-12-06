"""A page is text, a picture, or both. The agent sends only what that page needs."""

import io

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from app.agents.services.document_processor import parse_document
from app.agents.services.documents.chat_images import _add_pdf
from app.agents.services.documents.delivery import Delivery, choose_delivery
from app.agents.services.documents.pdf_pages import format_pdf, read_pdf


def test_text_page_stays_text_and_a_logo_does_not_become_a_picture():
    assert choose_delivery("Permit number 12345 issued for welding", []) == Delivery.TEXT
    assert choose_delivery("Permit number 12345 issued for welding", [(40, 40)]) == Delivery.TEXT


def test_scan_is_a_picture_and_a_captioned_figure_is_both():
    assert choose_delivery("", [(800, 1100)]) == Delivery.VISION
    assert choose_delivery("Figure 1 site layout", [(800, 600)]) == Delivery.BOTH


def test_text_pdf_is_read_as_text():
    pages = read_pdf(_text_pdf("Permit number 12345 issued for welding"))
    assert pages[0].delivery == Delivery.TEXT
    assert pages[0].images_for_model == ()
    rendered = format_pdf("permit.pdf", pages)
    assert "Permit number 12345" in rendered
    assert "picture" not in rendered.lower()


def test_scanned_pdf_page_is_sent_as_an_image():
    pages = read_pdf(_image_pdf(width=220, height=180))
    assert pages[0].delivery == Delivery.VISION
    assert pages[0].images_for_model
    rendered = parse_document(_image_pdf(width=220, height=180), "application/pdf", "scan.pdf")
    assert "This page is a picture" in rendered


def test_only_picture_pages_are_attached_to_the_turn():
    text_parts: list[dict] = []
    text_labels: list[str] = []
    _add_pdf(_text_pdf("Permit number 12345 issued for welding"), "permit.pdf", text_parts, text_labels)
    assert text_parts == []

    mixed_parts: list[dict] = []
    mixed_labels: list[str] = []
    omitted = _add_pdf(_mixed_pdf("Hot work permit for the north tank"), "mixed.pdf", mixed_parts, mixed_labels)
    assert omitted == 0
    assert mixed_labels == ["mixed.pdf page 1"]
    assert mixed_parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_mixed_pdf_page_keeps_the_text_and_the_picture():
    pages = read_pdf(_mixed_pdf("Hot work permit for the north tank"))
    assert pages[0].delivery == Delivery.BOTH
    assert "Hot work permit" in pages[0].text
    assert pages[0].images_for_model
    rendered = format_pdf("mixed.pdf", pages)
    assert "Hot work permit" in rendered
    assert "also has a picture" in rendered


def _text_pdf(words: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=300)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    _write_stream(writer, page, f"BT /F1 12 Tf 40 200 Td ({words}) Tj ET".encode())
    return _save(writer)


def _image_pdf(width: int, height: int) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=width + 20, height=height + 20)
    image = _image_object(writer, width, height)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): image})}
    )
    _write_stream(writer, page, f"q {width} 0 0 {height} 10 10 cm /Im0 Do Q".encode())
    return _save(writer)


def _mixed_pdf(words: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    image = _image_object(writer, 200, 160)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): image}),
        }
    )
    _write_stream(
        writer,
        page,
        f"BT /F1 12 Tf 40 360 Td ({words}) Tj ET q 200 0 0 160 20 40 cm /Im0 Do Q".encode(),
    )
    return _save(writer)


def _image_object(writer: PdfWriter, width: int, height: int):
    from PIL import Image

    picture = Image.new("RGB", (width, height), (180, 30, 30))
    stream = DecodedStreamObject()
    stream.set_data(picture.tobytes())
    stream.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(width),
            NameObject("/Height"): NumberObject(height),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    return writer._add_object(stream)


def _write_stream(writer: PdfWriter, page, data: bytes) -> None:
    stream = DecodedStreamObject()
    stream.set_data(data)
    page[NameObject("/Contents")] = writer._add_object(stream)


def _save(writer: PdfWriter) -> bytes:
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
