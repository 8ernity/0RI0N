use orion_desktop::backend::{validate_backend_url, BackendProfile};

#[test]
fn test_allows_https_and_localhost_only() {
    assert!(validate_backend_url("https://api.orion-security.io").is_ok());
    assert!(validate_backend_url("http://127.0.0.1:8000").is_ok());
    assert!(validate_backend_url("http://localhost:8000").is_ok());
    assert!(validate_backend_url("http://remote-insecure.com").is_err());
}

#[test]
fn test_default_backend_is_hosted_https() {
    let profile = BackendProfile::default();
    assert!(!profile.is_local);
    assert_eq!(profile.url, "https://orion-api-staging-8fd9.onrender.com");
    assert!(validate_backend_url(&profile.url).is_ok());
}
