//! `maploc`: the mapper behind the line (RFC-0069), as a program. Reads the line on its input, writes answers on its output,
//! one answer for each view and one reply for each ask. No file, no network, no clock: time comes with the messages. An error
//! ends it with one plain sentence on its error output.

use std::io::{BufRead, Write};

use maploc::line::Line;

fn main() {
    let mut line = Line::default();
    let (stdin, stdout) = (std::io::stdin(), std::io::stdout());
    let mut out = stdout.lock();
    for text in stdin.lock().lines() {
        let text = match text {
            Ok(t) => t,
            Err(e) => fail(&format!("the input cannot be read: {e}")),
        };
        if text.trim().is_empty() {
            continue;
        }
        match line.handle(&text) {
            Ok(Some(reply)) => {
                if writeln!(out, "{reply}").and_then(|_| out.flush()).is_err() {
                    std::process::exit(1);
                }
            }
            Ok(None) => {}
            Err(why) => fail(&why),
        }
    }
}

fn fail(why: &str) -> ! {
    eprintln!("maploc: {why}");
    std::process::exit(1);
}
