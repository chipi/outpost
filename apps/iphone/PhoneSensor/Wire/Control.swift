import Foundation

/// The reader's text messages: `{"start": [types]}` and `{"stop": [types]}` (WIRE.md, "Control").
enum Control: Equatable, Sendable {
    case start([WireType])
    case stop([WireType])

    /// Parse as `phonewire.control` does, with its wording, since the words go back to the reader as
    /// the `error` reply.
    static func parse(_ text: String) throws -> Control {
        let object: Any
        do {
            object = try JSONSerialization.jsonObject(with: Data(text.utf8))
        } catch {
            throw WireError.invalid("control: not JSON (\(error.localizedDescription))")
        }
        guard let dict = object as? [String: Any], dict.count == 1, let verb = dict.keys.first, verb == "start" || verb == "stop" else {
            throw WireError.invalid("control: expected one of start or stop, got \(text)")
        }
        guard let names = dict[verb] as? [Any], names.allSatisfy({ $0 is String }) else {
            throw WireError.invalid("\(verb): expected a list of type names")
        }
        let types = try names.map { any -> WireType in
            let name = any as! String
            guard let t = WireType(rawValue: name), t != .hello else { throw WireError.invalid("\(verb): unknown type '\(name)'") }
            return t
        }
        return verb == "start" ? .start(types) : .stop(types)
    }

    /// The text a reader sends, as Python's `json.dumps` writes it.
    var text: String {
        let (verb, types) = { () -> (String, [WireType]) in
            switch self {
            case .start(let t): return ("start", t)
            case .stop(let t): return ("stop", t)
            }
        }()
        return (try? JSONValue.object([(verb, .array(types.map { .string($0.rawValue) }))]).serialized(spaced: true)) ?? "{}"
    }
}

enum ErrorReply {
    /// `{"error": "<what>"}`, the phone's text reply to a control message it refuses.
    static func text(_ what: String) -> String {
        (try? JSONValue.object([("error", .string(what))]).serialized(spaced: true)) ?? "{\"error\": \"error\"}"
    }
}
