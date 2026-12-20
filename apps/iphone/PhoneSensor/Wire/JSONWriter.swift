import Foundation

/// A JSON value with ordered object keys: the wire's headers are compact JSON in a fixed key order
/// (apps/phone/golden/README.md), which a dictionary or `JSONEncoder` does not keep.
enum JSONValue: Sendable {
    case int(Int)
    case double(Double)
    case string(String)
    case bool(Bool)
    case null
    case array([JSONValue])
    case object([(String, JSONValue)])

    /// `spaced` is Python's default `json.dumps` (`, ` and `: `), which the control messages and the
    /// error reply use in the golden files; the headers are compact.
    func serialized(spaced: Bool = false) throws -> String {
        var out = ""
        try write(into: &out, spaced: spaced)
        return out
    }

    private func write(into out: inout String, spaced: Bool) throws {
        switch self {
        case .int(let v): out += String(v)
        case .double(let v):
            guard v.isFinite else { throw WireError.nonFinite }
            out += String(v)
        case .string(let s): out += JSONValue.quote(s)
        case .bool(let b): out += b ? "true" : "false"
        case .null: out += "null"
        case .array(let items):
            out += "["
            for (i, item) in items.enumerated() {
                if i > 0 { out += spaced ? ", " : "," }
                try item.write(into: &out, spaced: spaced)
            }
            out += "]"
        case .object(let pairs):
            out += "{"
            for (i, (key, value)) in pairs.enumerated() {
                if i > 0 { out += spaced ? ", " : "," }
                out += JSONValue.quote(key) + (spaced ? ": " : ":")
                try value.write(into: &out, spaced: spaced)
            }
            out += "}"
        }
    }

    private static func quote(_ s: String) -> String {
        var out = "\""
        for u in s.unicodeScalars {
            switch u {
            case "\"": out += "\\\""
            case "\\": out += "\\\\"
            case "\n": out += "\\n"
            case "\r": out += "\\r"
            case "\t": out += "\\t"
            default:
                if u.value < 0x20 { out += String(format: "\\u%04x", u.value) } else { out.unicodeScalars.append(u) }
            }
        }
        return out + "\""
    }
}
