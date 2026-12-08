# Public CA certificates for the Mini compatibility profile

These are public certificates only, with SHA-256 identities pinned in
`automatic_tls.py`. No installation keys or private keys belong in this folder.

- `issuer.pem`: EM DV TLS CA - G3B. Public download:
  https://repository.emsign.com/certs/EMDVTLSCAG3B.crt
- `parent.pem`: emSign Root TLS CA - G3, cross-signed by emSign ECC Root CA - G3.
  Fingerprint: `3094025792039a68af6e553686410bdab7c0d4a36b9084cba64202e35d6ebbdd`.
  This specific public variant is bundled to preserve the required chain.
- `anchor.pem`: emSign ECC Root CA - G3. Public download:
  https://repository.emsign.com/certs/emSignECCRootCAG3.crt

This hierarchy is affected by the publicly disclosed eMudhra incident and is
revoked/distrusted by modern clients. This folder does not assert current WebPKI
trust. Acceptance by particular speaker firmware must be tested separately.

Incident statement: https://emudhra.com/en/post/certificate-security-incident
Public certificate fingerprints: https://support.apple.com/en-us/149555
