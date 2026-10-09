//! A scheme's palette and roles, resolved into colours (config repo SPECS.md §3.2).

use anyhow::{Result, bail};

use super::model::{Colors, ROLES, Scheme, is_hex};
use crate::error::{UsageError, user};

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

/// `othala scheme set <n> <role> <value> [<role> <value>…]` applied to `s`:
/// a role takes `#rrggbb` or one of the scheme's palette keys. Nothing
/// changes unless every pair is good.
pub fn set(s: &mut Scheme, args: &[String]) -> Result<()> {
    if args.len() < 2 || !args.len().is_multiple_of(2) {
        return Err(UsageError("usage: othala scheme set <name> <role> <value> [<role> <value>…]".into()).into());
    }
    for pair in args.chunks_exact(2) {
        let (role, value) = (&pair[0], &pair[1]);
        if !ROLES.contains(&role.as_str()) {
            return Err(user(format!("{role} is not a colour role (see docs/contract.md for the 34 roles)")));
        }
        if !is_hex(value) && !s.palette.contains_key(value) {
            return Err(user(format!("{value} is neither #rrggbb nor a palette key of this scheme")));
        }
    }
    for pair in args.chunks_exact(2) {
        s.roles.insert(pair[0].clone(), pair[1].clone());
    }
    Ok(())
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
    fn set_takes_hex_or_a_palette_key_and_is_all_or_nothing() {
        let args = |a: &[&str]| a.iter().map(|s| (*s).to_owned()).collect::<Vec<_>>();
        let mut s = scheme(&[("ink", "#112233")], &[("base", "#000000")]);
        set(&mut s, &args(&["base", "ink", "primary", "#FF0066"])).unwrap_or_else(|e| panic!("{e}"));
        assert_eq!((s.roles["base"].as_str(), s.roles["primary"].as_str()), ("ink", "#FF0066"));

        for bad in [&["nope", "#000000"][..], &["base", "#12345"], &["base", "gone"], &["base"]] {
            let before = s.roles.clone();
            assert!(set(&mut s, &args(bad)).is_err(), "{bad:?}");
            assert_eq!(s.roles, before);
        }
        let e = set(&mut s, &args(&["base", "#000000", "nope", "#000000"])).unwrap_err();
        assert!(e.to_string().starts_with("nope is not a colour role"), "{e}");
        assert_eq!(s.roles["base"], "ink", "the good pair before a bad one is not applied");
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
