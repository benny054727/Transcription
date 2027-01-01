// A .docx is a zip of XML files; this writes an uncompressed one.
function zip(files) {
  const enc = new TextEncoder(), out = [], central = [];
  let offset = 0, size = 0;
  const crc = b => { let c = -1; for (const x of b) { c ^= x; for (let k = 0; k < 8; k++) c = c >>> 1 ^ (c & 1 ? 0xEDB88320 : 0); } return ~c >>> 0; };
  const pack = fields => {
    const v = new DataView(new ArrayBuffer(fields.reduce((n, f) => n + f[0], 0)));
    let p = 0;
    for (const [n, x] of fields) { n === 2 ? v.setUint16(p, x, true) : v.setUint32(p, x, true); p += n; }
    return new Uint8Array(v.buffer);
  };
  for (const [path, body] of files) {
    const name = enc.encode(path), bytes = enc.encode(body);
    const common = [[2, 20], [2, 0x800], [2, 0], [2, 0], [2, 33], [4, crc(bytes)], [4, bytes.length], [4, bytes.length], [2, name.length], [2, 0]];
    const head = pack([[4, 0x04034b50], ...common]);
    const entry = pack([[4, 0x02014b50], [2, 20], ...common, [2, 0], [2, 0], [2, 0], [4, 0], [4, offset]]);
    out.push(head, name, bytes);
    central.push(entry, name);
    offset += head.length + name.length + bytes.length;
    size += entry.length + name.length;
  }
  return [...out, ...central, pack([[4, 0x06054b50], [2, 0], [2, 0], [2, files.length], [2, files.length], [4, size], [4, offset], [2, 0]])];
}

// rows: [[bold lead-in, text]]
function docx(title, rows) {
  const esc = s => s.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const run = (s, bold, pt) => `<w:r><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>${bold ? "<w:b/><w:bCs/>" : ""}<w:sz w:val="${pt * 2}"/><w:szCs w:val="${pt * 2}"/><w:rtl/></w:rPr><w:t xml:space="preserve">${esc(s)}</w:t></w:r>`;
  const para = runs => `<w:p><w:pPr><w:bidi/><w:spacing w:after="160"/></w:pPr>${runs}</w:p>`;
  const body = para(run(title, true, 16)) + rows.map(([lead, text]) => para(run(lead, true, 12) + run(text, false, 12))).join("");
  const xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
  return zip([
    ["[Content_Types].xml", xml + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'],
    ["_rels/.rels", xml + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'],
    ["word/document.xml", xml + `<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="708" w:footer="708" w:gutter="0"/><w:bidi/></w:sectPr></w:body></w:document>`],
  ]);
}
