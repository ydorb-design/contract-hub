import SwiftUI
import UIKit

/// Ember palette from the hub's style.css, as light/dark dynamic colours, plus
/// the app's shape and spacing tokens.
enum Theme {
    private static func dynamic(_ light: UInt32, _ dark: UInt32) -> Color {
        Color(UIColor { $0.userInterfaceStyle == .dark ? UIColor(hex: dark) : UIColor(hex: light) })
    }

    static let bg = dynamic(0xF6F3EE, 0x0F0E0D)
    static let surface = dynamic(0xFFFFFF, 0x1B1917)
    static let surface2 = dynamic(0xF3EEE6, 0x25221F)
    static let border = dynamic(0xEBE4D9, 0x2B2724)
    static let text = dynamic(0x1C1917, 0xF5F1EA)
    static let text2 = dynamic(0x57514B, 0xB9B0A4)
    static let text3 = dynamic(0x6D655C, 0x958C80)
    // Light value darkened from the web #ea580c so text links pass AA (4.5:1) on white.
    static let accent = dynamic(0xC2410C, 0xF97316)
    static let accentText = dynamic(0xB23C0A, 0xFDBA74)
    static let accentSoft = dynamic(0xFFEDD5, 0x34241A)
    static let onAccent = Color(UIColor(hex: 0x1C1006))
    static let red = dynamic(0xB91C1C, 0xFCA5A5)
    static let redSoft = dynamic(0xFEE2E2, 0x3A1D1B)
    static let green = dynamic(0x166534, 0x86EFAC)
    static let greenSoft = dynamic(0xDCFCE7, 0x15291C)
    static let violet = dynamic(0x5B21B6, 0xC4B5FD)
    static let violetSoft = dynamic(0xEDE9FE, 0x272240)
    static let blue = dynamic(0x1D4ED8, 0x93C5FD)
    static let blueSoft = dynamic(0xDBEAFE, 0x172538)

    /// Amber to orange. Dark text (onAccent) on it stays at 4.6:1 or better across the whole ramp.
    static let gradient = LinearGradient(
        colors: [Color(UIColor(hex: 0xFBBF24)), Color(UIColor(hex: 0xF97316)), Color(UIColor(hex: 0xEA580C))],
        startPoint: .topLeading, endPoint: .bottomTrailing)

    // Shape tokens. Corners are concentric: a control inside a card uses
    // radius = card radius - card inset, so the curves run parallel.
    /// Cards, banners and the hero card.
    static let radius: CGFloat = 20
    /// Inset for cards that hold controls edge to edge (e.g. the timer).
    static let controlInset: CGFloat = 8
    /// Buttons and fields, everywhere. Equals radius - controlInset.
    static let controlRadius: CGFloat = 12
    /// Inset for cards that hold text.
    static let cardPadding: CGFloat = 16
    static let gutter: CGFloat = 16
    static let minTap: CGFloat = 44
}

extension UIColor {
    convenience init(hex: UInt32) {
        self.init(red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
    }
}

extension Shape where Self == RoundedRectangle {
    static var card: RoundedRectangle { RoundedRectangle(cornerRadius: Theme.radius, style: .continuous) }
    static var control: RoundedRectangle { RoundedRectangle(cornerRadius: Theme.controlRadius, style: .continuous) }
}

/// Soft card with a hairline border, like the hub's.
struct Card<Content: View>: View {
    var padding: CGFloat = Theme.cardPadding
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) { content }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(padding)
            .background(Theme.surface, in: .card)
            .overlay(RoundedRectangle.card.strokeBorder(Theme.border, lineWidth: 1))
    }
}

struct SectionHeader: View {
    let title: String
    var trailing: String?

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.headline).foregroundStyle(Theme.text)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 8)
            if let trailing {
                Text(trailing).font(.subheadline).monospacedDigit().foregroundStyle(Theme.text3)
                    .accessibilityHidden(true)
            }
        }
    }
}

/// Small rounded label, e.g. "Online" or "High". Its icon is decorative, so VoiceOver skips it.
struct Pill: View {
    let text: String
    let fg: Color
    let bg: AnyShapeStyle
    let icon: String?

    init(text: String, fg: Color = Theme.text2, bg: Color = Theme.surface2, icon: String? = nil) {
        self.text = text; self.fg = fg; self.bg = AnyShapeStyle(bg); self.icon = icon
    }

    /// Accent pill: dark text on the gradient, which passes contrast in light and dark.
    init(accent text: String, icon: String? = nil) {
        self.text = text; self.fg = Theme.onAccent; self.bg = AnyShapeStyle(Theme.gradient); self.icon = icon
    }

    var body: some View {
        HStack(spacing: 4) {
            if let icon { Image(systemName: icon).imageScale(.small).accessibilityHidden(true) }
            Text(text)
        }
        .font(.caption.weight(.semibold))
        .foregroundStyle(fg)
        .padding(.horizontal, 8).padding(.vertical, 3)
        .background(bg, in: Capsule())
    }
}

/// Gradient button with dark text, matching the hub's primary button.
struct PrimaryButtonStyle: ButtonStyle {
    var fullWidth = true

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .lineLimit(1)
            .foregroundStyle(Theme.onAccent)
            .padding(.horizontal, 18).frame(minHeight: 48)
            .frame(maxWidth: fullWidth ? .infinity : nil)
            .background(Theme.gradient, in: .control)
            .contentShape(.control)
            .opacity(configuration.isPressed ? 0.85 : 1)
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
            .animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

struct SecondaryButtonStyle: ButtonStyle {
    var fullWidth = true

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .foregroundStyle(Theme.text)
            .padding(.horizontal, 18).frame(minHeight: 48)
            .frame(maxWidth: fullWidth ? .infinity : nil)
            .background(Theme.surface2, in: .control)
            .contentShape(.control)
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// Round tick button with a 44pt hit area. The circle grows with Dynamic Type.
struct CheckButton: View {
    let done: Bool
    let label: String
    let action: () -> Void
    @ScaledMetric(relativeTo: .body) private var scaled: CGFloat = 24
    /// Grows with text, but capped so it never crowds the title at accessibility sizes.
    private var size: CGFloat { min(scaled, 32) }

    var body: some View {
        Button(action: action) {
            ZStack {
                if done {
                    Circle().fill(Theme.gradient).frame(width: size, height: size)
                    Image(systemName: "checkmark").font(.system(size: size * 0.5, weight: .bold))
                        .foregroundStyle(Theme.onAccent)
                } else {
                    Circle().strokeBorder(Theme.text3, lineWidth: 1.8).frame(width: size, height: size)
                }
            }
            .frame(minWidth: Theme.minTap, minHeight: Theme.minTap)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(done ? "Done: \(label)" : "Mark \(label) as done")
        .sensoryFeedback(.success, trigger: done)
    }
}

struct EmptyState: View {
    let icon: String
    let title: String
    let message: String

    var body: some View {
        ContentUnavailableView {
            Label(title, systemImage: icon)
        } description: {
            Text(message)
        }
        .foregroundStyle(Theme.text2)
    }
}

/// Error strip shown at the top of a screen when the hub can't be reached.
struct ErrorBanner: View {
    let message: String
    let retry: () -> Void

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            Image(systemName: "wifi.exclamationmark").foregroundStyle(Theme.red).accessibilityHidden(true)
            Text(message).font(.subheadline).foregroundStyle(Theme.text)
                .frame(maxWidth: .infinity, alignment: .leading)
                .fixedSize(horizontal: false, vertical: true)
            Button("Retry", action: retry)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Theme.red)
                .frame(minWidth: Theme.minTap, minHeight: Theme.minTap)
                .contentShape(Rectangle())
        }
        .padding(.leading, 16).padding(.trailing, 8).padding(.vertical, 6)
        .background(Theme.redSoft, in: .card)
    }
}

struct Toast: View {
    let text: String
    var body: some View {
        Label(text, systemImage: "checkmark.circle.fill")
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(Theme.text)
            .padding(.horizontal, 16).padding(.vertical, 12)
            .background(.regularMaterial, in: Capsule())
            .overlay(Capsule().strokeBorder(Theme.border))
            .shadow(color: .black.opacity(0.25), radius: 16, y: 8)
            .padding(.horizontal, Theme.gutter)
    }
}

/// Lays pills and metadata out in a row, wrapping onto new lines when they don't fit
/// (large text sizes, small phones) instead of truncating or squashing.
struct FlowLayout: Layout {
    var spacing: CGFloat = 6
    var lineSpacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let maxWidth = proposal.width ?? .infinity
        let rows = arrange(maxWidth: maxWidth, subviews: subviews)
        let width = rows.map(\.width).max() ?? 0
        let height = rows.reduce(0) { $0 + $1.height } + lineSpacing * CGFloat(max(rows.count - 1, 0))
        return CGSize(width: maxWidth.isFinite ? min(width, maxWidth) : width, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for row in arrange(maxWidth: bounds.width, subviews: subviews) {
            var x = bounds.minX
            for item in row.items {
                subviews[item.index].place(at: CGPoint(x: x, y: y + (row.height - item.size.height) / 2),
                                           proposal: ProposedViewSize(item.size))
                x += item.size.width + spacing
            }
            y += row.height + lineSpacing
        }
    }

    private struct Item { let index: Int; let size: CGSize }
    private struct Row { var items: [Item] = []; var width: CGFloat = 0; var height: CGFloat = 0 }

    private func arrange(maxWidth: CGFloat, subviews: Subviews) -> [Row] {
        var rows: [Row] = []
        var row = Row()
        for i in subviews.indices {
            var size = subviews[i].sizeThatFits(.unspecified)
            if size.width > maxWidth {
                size = subviews[i].sizeThatFits(ProposedViewSize(width: maxWidth, height: nil))
                size.width = min(size.width, maxWidth)
            }
            if !row.items.isEmpty && row.width + spacing + size.width > maxWidth {
                rows.append(row)
                row = Row()
            }
            row.width += (row.items.isEmpty ? 0 : spacing) + size.width
            row.height = max(row.height, size.height)
            row.items.append(Item(index: i, size: size))
        }
        if !row.items.isEmpty { rows.append(row) }
        return rows
    }
}
