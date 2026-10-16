// Development pages are only accepted on a local HTTP origin.
function developmentOrigin(value = process.env.ECHO_DEV_RENDERER_URL) {
  if (!value) return null;
  const url = new URL(value);
  if (
    url.protocol !== "http:" ||
    !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname) ||
    url.username ||
    url.password
  ) {
    throw new Error("ECHO_DEV_RENDERER_URL must be a loopback HTTP URL.");
  }
  return url.origin;
}

module.exports = { developmentOrigin };
