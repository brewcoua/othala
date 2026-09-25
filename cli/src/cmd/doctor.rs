//! `othala doctor`.

use std::io::Write;
use std::process::ExitCode;

use anyhow::Result;

use crate::context::Ctx;
use crate::doctor;

pub fn doctor(ctx: &Ctx, json: bool) -> Result<ExitCode> {
    let _span = tracing::info_span!("doctor").entered();
    let report = doctor::run(&ctx.sys);
    if json {
        writeln!(std::io::stdout().lock(), "{}", serde_json::to_string_pretty(&report)?)?;
    } else {
        report.print(ctx.caps);
    }
    Ok(if report.ok() { ExitCode::SUCCESS } else { ExitCode::FAILURE })
}
