import SwiftUI

/// Renders the hub's note Markdown: headings, lists, checkboxes, quotes, code,
/// plus inline bold/italic/links. [[Wiki links]] and #tags get the accent colour.
struct MarkdownView: View {
    let text: String

    private enum Block: Hashable {
        case heading(Int, String)
        case paragraph(String)
        case bullet(String, indent: Int)
        case numbered(String, String, indent: Int)
        case check(Bool, String, indent: Int)
        case quote(String)
        case code(String)
        case rule
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                view(for: block)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .textSelection(.enabled)
    }

    @ViewBuilder
    private func view(for block: Block) -> some View {
        switch block {
        case .heading(let level, let s):
            inline(s)
                .font(level == 1 ? .title2.weight(.bold) : level == 2 ? .title3.weight(.semibold) : .headline)
                .foregroundStyle(Theme.text)
                .padding(.top, level <= 2 ? 10 : 4)
                .accessibilityAddTraits(.isHeader)
        case .paragraph(let s):
            inline(s).font(.body).foregroundStyle(Theme.text).lineSpacing(3)
        case .bullet(let s, let indent):
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text("•").foregroundStyle(Theme.accent).accessibilityHidden(true)
                inline(s).foregroundStyle(Theme.text).lineSpacing(2)
            }
            .padding(.leading, CGFloat(indent) * 18)
        case .numbered(let n, let s, let indent):
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(n).monospacedDigit().foregroundStyle(Theme.text3)
                inline(s).foregroundStyle(Theme.text).lineSpacing(2)
            }
            .padding(.leading, CGFloat(indent) * 18)
        case .check(let done, let s, let indent):
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Image(systemName: done ? "checkmark.square.fill" : "square")
                    .foregroundStyle(done ? Theme.accent : Theme.text3)
                    .accessibilityLabel(done ? "Done" : "Not done")
                inline(s).foregroundStyle(done ? Theme.text3 : Theme.text).strikethrough(done, color: Theme.text3)
            }
            .padding(.leading, CGFloat(indent) * 18)
        case .quote(let s):
            HStack(spacing: 12) {
                RoundedRectangle(cornerRadius: 2).fill(Theme.accent).frame(width: 3)
                inline(s).italic().foregroundStyle(Theme.text2)
            }
            .fixedSize(horizontal: false, vertical: true)
        case .code(let s):
            Text(s).font(.system(.callout, design: .monospaced)).foregroundStyle(Theme.text)
                .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                .background(Theme.surface2, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        case .rule:
            Divider().overlay(Theme.border).padding(.vertical, 6)
        }
    }

    // MARK: Inline

    private func inline(_ s: String) -> Text {
        Text(Self.attributed(s))
    }

    static func attributed(_ raw: String) -> AttributedString {
        // [[Target|label]] -> label, [[Target]] -> Target, marked with a hub:// link so it can be coloured.
        var s = raw
        if let re = try? NSRegularExpression(pattern: #"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]"#) {
            let ns = s as NSString
            var out = ""
            var last = 0
            for m in re.matches(in: s, range: NSRange(location: 0, length: ns.length)) {
                out += ns.substring(with: NSRange(location: last, length: m.range.location - last))
                let target = ns.substring(with: m.range(at: 1)).trimmingCharacters(in: .whitespaces)
                let label = m.range(at: 2).location != NSNotFound ? ns.substring(with: m.range(at: 2)) : target
                out += "[\(label)](hub://link)"
                last = m.range.location + m.range.length
            }
            out += ns.substring(from: last)
            s = out
        }
        var attr = (try? AttributedString(markdown: s, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))) ?? AttributedString(raw)
        for run in attr.runs {
            if let url = run.link, url.scheme == "hub" {
                attr[run.range].link = nil
                attr[run.range].foregroundColor = Theme.accentText
                attr[run.range].underlineStyle = .single
            }
        }
        // #tags
        let plain = String(attr.characters)
        if let re = try? NSRegularExpression(pattern: #"(?<![\w/&])#[A-Za-z][\w-]*"#) {
            for m in re.matches(in: plain, range: NSRange(plain.startIndex..., in: plain)) {
                guard let r = Range(m.range, in: plain),
                      let lo = AttributedString.Index(r.lowerBound, within: attr),
                      let hi = AttributedString.Index(r.upperBound, within: attr) else { continue }
                attr[lo..<hi].foregroundColor = Theme.violet
            }
        }
        return attr
    }

    // MARK: Blocks

    private var blocks: [Block] {
        var out: [Block] = []
        var para: [String] = []
        var code: [String]?

        func flush() {
            if !para.isEmpty { out.append(.paragraph(para.joined(separator: " "))); para = [] }
        }

        for rawLine in text.replacingOccurrences(of: "\r\n", with: "\n").components(separatedBy: "\n") {
            if rawLine.trimmingCharacters(in: .whitespaces).hasPrefix("```") {
                if let c = code { out.append(.code(c.joined(separator: "\n"))); code = nil } else { flush(); code = [] }
                continue
            }
            if code != nil { code!.append(rawLine); continue }

            let leading = rawLine.prefix { $0 == " " || $0 == "\t" }.count
            let indent = min(leading / 2, 3)
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            if line.isEmpty { flush(); continue }

            if line.hasPrefix("#"), let space = line.firstIndex(of: " "), line[..<space].allSatisfy({ $0 == "#" }) {
                flush()
                out.append(.heading(line.distance(from: line.startIndex, to: space), String(line[line.index(after: space)...])))
            } else if line == "---" || line == "***" {
                flush(); out.append(.rule)
            } else if line.hasPrefix("- [ ] ") || line.hasPrefix("* [ ] ") {
                flush(); out.append(.check(false, String(line.dropFirst(6)), indent: indent))
            } else if line.lowercased().hasPrefix("- [x] ") || line.lowercased().hasPrefix("* [x] ") {
                flush(); out.append(.check(true, String(line.dropFirst(6)), indent: indent))
            } else if line.hasPrefix("- ") || line.hasPrefix("* ") || line.hasPrefix("+ ") {
                flush(); out.append(.bullet(String(line.dropFirst(2)), indent: indent))
            } else if let dot = line.firstIndex(where: { $0 == "." || $0 == ")" }), dot > line.startIndex,
                      line[..<dot].allSatisfy(\.isNumber), line[line.index(after: dot)...].hasPrefix(" ") {
                flush(); out.append(.numbered(String(line[...dot]), String(line[line.index(dot, offsetBy: 2)...]), indent: indent))
            } else if line.hasPrefix(">") {
                flush(); out.append(.quote(line.dropFirst().trimmingCharacters(in: .whitespaces)))
            } else {
                para.append(line)
            }
        }
        if let c = code { out.append(.code(c.joined(separator: "\n"))) }
        flush()
        return out
    }
}
