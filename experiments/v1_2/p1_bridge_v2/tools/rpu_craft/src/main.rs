//! P1-B2a probe helper over libdovi 3.3.2 (same crate as rpu_bridge).
//!
//! Modes (all parse, mutate and re-write with libdovi, fixing the CRC):
//!   `no-dm <in> <out>`      clear `vdr_dm_metadata_present_flag`, drop DM data
//!                           -> exercises bridge `has_dm == 0`.
//!   `no-v40 <in> <out>`     drop `cmv40_metadata` -> `has_v40 == 0`, no L8.
//!   `compressed <in> <out>` set `reserved_zero_3bits = 1` and
//!                           `vdr_dm_data.compressed = true` -> `dm_compressed == 1`
//!                           (base matrix/source fields are not in the bitstream).
//! dovi_tool cannot emit these frames from XML, so this is the only way to
//! exercise those bridge paths with CRC-valid NALs.
//!
//! libdovi's writer calls `validate()`; a no-DM frame passes validation, while
//! >8 L2 / >5 L8 blocks do not, which is why overflow cannot be crafted here.

use std::env;
use std::fs;

use dolby_vision::rpu::dovi_rpu::DoviRpu;

fn main() -> anyhow::Result<()> {
    let args: Vec<String> = env::args().collect();
    if args.len() < 4 {
        eprintln!("usage: rpu_craft <no-dm|no-v40|compressed> <in.rpu> <out.rpu>");
        std::process::exit(2);
    }
    let data = fs::read(&args[2])?;
    let mut rpu = DoviRpu::parse_unspec62_nalu(&data)?;
    match args[1].as_str() {
        "no-dm" => {
            rpu.header.vdr_dm_metadata_present_flag = false;
            rpu.vdr_dm_data = None;
        }
        "no-v40" => {
            if let Some(dm) = rpu.vdr_dm_data.as_mut() {
                dm.cmv40_metadata = None;
            }
        }
        "compressed" => {
            rpu.header.reserved_zero_3bits = 1;
            if let Some(dm) = rpu.vdr_dm_data.as_mut() {
                dm.compressed = true;
            }
        }
        other => {
            eprintln!("unknown mode {other}");
            std::process::exit(2);
        }
    }
    rpu.modified = true;
    let enc = rpu.write_hevc_unspec62_nalu()?;
    // Same framing as the review harness: 4-byte start code + NAL payload
    // (the 0x7C01 UNSPEC62 NAL header written by libdovi is dropped).
    let mut out = vec![0u8, 0, 0, 1];
    out.extend_from_slice(&enc[2..]);
    fs::write(&args[3], &out)?;
    println!("wrote {} ({} bytes)", args[3], out.len());
    Ok(())
}
