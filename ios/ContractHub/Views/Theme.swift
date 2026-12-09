import SwiftUI
import UIKit

/// Ember palette from the hub's style.css, as light/dark dynamic colours.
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

    static let gradient = LinearGradient(
        colors: [Color(UIColor(hex: 0xFBBF24)), Color(UIColor(hex: 0xF97316)), Color(UIColor(hex: 0xEA580C))],
        startPoint: .topLeading, endPoint: .bottomTrailing)

    static let radius: CGFloat = 16
    static let gutter: CGFloat = 16
}

extension UIColor {
    convenience init(hex: UInt32) {
        self.init(red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
    }
}

/// Soft borderless card, like the hub's.
struct Card<Content: View>: View {
    var padding: CGFloat = 16
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) { content }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(padding)
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.radius, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: Theme.radius, style: .continuous).strokeBorder(Theme.border, lineWidth: 1))
    }
}

struct SectionHeader: View {
    let title: String
    var trailing: String?

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.headline).foregroundStyle(Theme.text)
                .accessibilityAddTraits(.isHeader)
            Spacer()
            if let trailing { Text(trailing).font(.subheadline).foregroundStyle(Theme.text3) }
        }
    }
}

/// Small rounded label, e.g. "Online" or "High".
struct Pill: View {
    let text: String
    var fg: Color = Theme.text2
    var bg: Color = Theme.surface2
    var icon: String?

    var body: some View {
        HStack(spacing: 4) {
            if let icon { Image(systemName: icon).imageScale(.small) }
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
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .foregroundStyle(Theme.onAccent)
            .padding(.horizontal, 18).frame(minHeight: 48)
            .frame(maxWidth: .infinity)
            .background(Theme.gradient, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            .opacity(configuration.isPressed ? 0.85 : 1)
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
            .animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

struct SecondaryButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .foregroundStyle(Theme.text)
            .padding(.horizontal, 18).frame(minHeight: 48)
            .frame(maxWidth: .infinity)
            .background(Theme.surface2, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// Round tick button with a 44pt hit area.
struct CheckButton: View {
    let done: Bool
    let label: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            ZStack {
                Circle().strokeBorder(done ? Color.clear : Theme.text3, lineWidth: 1.8)
                    .background(Circle().fill(done ? Theme.accent : Color.clear))
                    .frame(width: 24, height: 24)
                if done { Image(systemName: "checkmark").font(.caption.weight(.bold)).foregroundStyle(Theme.onAccent) }
            }
            .frame(width: 44, height: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(done ? "Mark \(label) as not done" : "Mark \(label) as done")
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
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: "wifi.exclamationmark").foregroundStyle(Theme.red).accessibilityHidden(true)
            Text(message).font(.subheadline).foregroundStyle(Theme.text).frame(maxWidth: .infinity, alignment: .leading)
            Button("Retry", action: retry).font(.subheadline.weight(.semibold)).tint(Theme.accentText)
        }
        .padding(14)
        .background(Theme.redSoft, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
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
    }
}
