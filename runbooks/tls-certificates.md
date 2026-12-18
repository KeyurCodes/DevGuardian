# TLS certificate expiry

## Symptoms
- `certificate has expired` / `x509: certificate has expired or is not yet valid`
- `SSLError: CERTIFICATE_VERIFY_FAILED`
- Sudden failure of all HTTPS calls to one host

## Likely causes
- cert-manager renewal failed (ACME challenge, DNS, rate limits)
- Manually installed certificate past its expiry date

## Remediation
1. Check expiry: `openssl s_client -connect host:443 | openssl x509 -noout -dates`.
2. Inspect cert-manager: `kubectl describe certificate` and the related `CertificateRequest`.
3. Renew the certificate and roll the ingress or the pods that mount it.
4. Add an alert for certificates expiring within 14 days.
