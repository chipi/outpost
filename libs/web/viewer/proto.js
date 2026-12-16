// Decoders for the channels a source advertises. A protobuf channel carries its schema, a FileDescriptorSet, in the advertisement: protobufjs's
// descriptor extension (vendored, libs/web/vendor/npm) turns it into reflection types, so no Foxglove message has a decoder written by hand.
// A JSON channel is JSON. The page that loads this must map "/npm/" to the vendored folder in its import map.

let lib = null;
const loadLib = () => (lib ??= import('/npm/protobufjs@7.5.4/ext/descriptor/+esm').then((m) => m.default));

const types = new Map();   // schema bytes as base64 + name -> Type, so a reconnect decodes with the types it has
const text = new TextDecoder();

const bytesOf = (b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));

// makeDecoder(channel) -> Promise<(payload: Uint8Array) => object>
export async function makeDecoder(channel) {
  if (channel.encoding === 'json') return (payload) => JSON.parse(text.decode(payload));
  if (channel.encoding !== 'protobuf' || channel.schemaEncoding !== 'protobuf' || !channel.schema) {
    throw new Error(`channel ${channel.topic}: encoding ${channel.encoding} with schema ${channel.schemaEncoding} is not drawn`);
  }
  const key = channel.schemaName + '\n' + channel.schema;
  let type = types.get(key);
  if (!type) {
    const descriptor = await loadLib();
    const root = descriptor.root.constructor.fromDescriptor(bytesOf(channel.schema));
    type = root.lookupType(channel.schemaName);
    types.set(key, type);
  }
  // our own stats message is read as a plain object with its int64 fields as numbers (a protobufjs Long is not arithmetic); a field the sender left off is absent
  if (channel.schemaName === 'outpost.SensorStats') return (payload) => type.toObject(type.decode(payload), { longs: Number, arrays: true });
  return (payload) => type.decode(payload);
}
