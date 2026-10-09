//! A scheme's palette and roles, resolved into colours (config repo SPECS.md §3.2).

use anyhow::{Result, bail};

use super::model::{Colors, ROLES, Scheme, is_hex};

/// Resolve a scheme into a role → `#rrggbb` map, lowercased, in role order.
/// A role names a palette key or carries a literal hex value.
pub fn colors(s: &Scheme) -> Result<Colors> {
    let bad: Vec<&str> = s.palette.iter().filter(|(_, v)| !is_hex(v)).map(|(k, _)| k.as_str()).collect();
    if !bad.is_empty() {
        bail!("palette entries are not #rrggbb: {}", bad.join(", "));
    }
    let missing: Vec<&str> = ROLES.iter().copied().filter(|r| !s.roles.contains_key(*r)).collect();
    if !missing.is_empty() {
        bail!("missing role(s): {}", missing.join(", "));
    }
    let mut out = Colors::new();
    for role in ROLES {
        let v = &s.roles[role];
        let hex = if is_hex(v) {
            v
        } else if let Some(p) = s.palette.get(v) {
            p
        } else {
            bail!("role {role} references unknown palette key \"{v}\"");
        };
        out.insert(role.to_owned(), hex.to_ascii_lowercase());
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use indexmap::IndexMap;

    use super::*;

    fn scheme(palette: &[(&str, &str)], roles: &[(&str, &str)]) -> Scheme {
        let m = |kv: &[(&str, &str)]| kv.iter().map(|(k, v)| ((*k).to_owned(), (*v).to_owned())).collect();
        Scheme { name: None, variant: None, description: None, palette: m(palette), roles: m(roles) }
    }

    fn all_roles(v: &str) -> Vec<(&'static str, String)> {
        ROLES.iter().map(|r| (*r, v.to_owned())).collect()
    }

    #[test]
    fn roles_resolve_through_the_palette_and_lowercase() {
        let mut roles: IndexMap<String, String> =
            all_roles("#AABBCC").into_iter().map(|(k, v)| (k.to_owned(), v)).collect();
        roles.insert("primary".into(), "ink".into());
        let s = Scheme { roles, ..scheme(&[("ink", "#112233")], &[]) };
        let c = colors(&s).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!(c["base"], "#aabbcc");
        assert_eq!(c["primary"], "#112233");
        assert_eq!(c.keys().map(String::as_str).collect::<Vec<_>>(), ROLES);
    }

    #[test]
    fn errors_name_what_is_wrong() {
        let e = colors(&scheme(&[("a", "red"), ("b", "#12345")], &[])).unwrap_err();
        assert_eq!(e.to_string(), "palette entries are not #rrggbb: a, b");

        let e = colors(&scheme(&[], &[("base", "#000000")])).unwrap_err();
        assert!(e.to_string().starts_with("missing role(s): surface, surface_alt, "), "{e}");

        let roles: Vec<(&str, String)> = all_roles("nope");
        let roles: Vec<(&str, &str)> = roles.iter().map(|(k, v)| (*k, v.as_str())).collect();
        let e = colors(&scheme(&[], &roles)).unwrap_err();
        assert_eq!(e.to_string(), "role base references unknown palette key \"nope\"");
    }
}
