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
  // our own stats message and the phone's status are read as plain objects with their int64 fields as numbers (a protobufjs Long is not arithmetic); a field the sender left off is
  // absent, which is how the status says the phone gave no battery, no charging state or no reason (a zero would be a reading)
  if (channel.schemaName === 'outpost.SensorStats' || channel.schemaName === 'outpost.PhoneStatus') return (payload) => type.toObject(type.decode(payload), { longs: Number, arrays: true });
  // the IMU, the pose and a LEGO sensor's reading are read as plain objects too: int64 stamps as numbers, and a proto3 zero as a number, not an absent key (a turn rate of exactly 0 is a reading);
  // with defaults a message field the sender left off (the magnetic field of a device that gives none) is null
  if (channel.schemaName === 'outpost.Imu' || channel.schemaName === 'foxglove.PoseInFrame' || channel.schemaName === 'outpost.Reading') return (payload) => type.toObject(type.decode(payload), { longs: Number, arrays: true, defaults: true });
  return (payload) => type.decode(payload);
}
