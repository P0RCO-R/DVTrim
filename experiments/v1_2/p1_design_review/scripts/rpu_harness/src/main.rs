//! Review-only harness over libdovi 3.3.2 (same crate version as DVTrim's
//! rpu_bridge).  Used to (a) print the block order libdovi parses and
//! (b) write RPUs whose block order/duplication dovi_tool cannot generate,
//! so that the "RPU bitstream order" claims can be tested independently.
use std::env;
use std::fs;

use dolby_vision::rpu::dovi_rpu::DoviRpu;
use dolby_vision::rpu::extension_metadata::blocks::ExtMetadataBlock;
use dolby_vision::rpu::extension_metadata::{DmData, WithExtMetadataBlocks};

fn dump(prefix: &str, blocks: &[ExtMetadataBlock]) {
    for (i, b) in blocks.iter().enumerate() {
        match b {
            ExtMetadataBlock::Level1(x) => {
                println!("{prefix}[{i}] L1 min={} avg={} max={}", x.min_pq, x.avg_pq, x.max_pq)
            }
            ExtMetadataBlock::Level2(x) => println!(
                "{prefix}[{i}] L2 target_max_pq={} slope={} offset={} power={} chroma={} sat={} ms={}",
                x.target_max_pq, x.trim_slope, x.trim_offset, x.trim_power,
                x.trim_chroma_weight, x.trim_saturation_gain, x.ms_weight
            ),
            ExtMetadataBlock::Level3(x) => println!(
                "{prefix}[{i}] L3 min={} avg={} max={}",
                x.min_pq_offset, x.avg_pq_offset, x.max_pq_offset
            ),
            ExtMetadataBlock::Level5(x) => println!(
                "{prefix}[{i}] L5 left={} right={} top={} bottom={}",
                x.active_area_left_offset, x.active_area_right_offset,
                x.active_area_top_offset, x.active_area_bottom_offset
            ),
            ExtMetadataBlock::Level6(x) => println!(
                "{prefix}[{i}] L6 max_dml={} min_dml={}",
                x.max_display_mastering_luminance, x.min_display_mastering_luminance
            ),
            ExtMetadataBlock::Level8(x) => println!(
                "{prefix}[{i}] L8 len={} tid={} slope={} offset={} power={} chroma={} sat={} ms={} mid={} clip={} satvec={:?} huevec={:?}",
                x.length, x.target_display_index, x.trim_slope, x.trim_offset,
                x.trim_power, x.trim_chroma_weight, x.trim_saturation_gain,
                x.ms_weight, x.target_mid_contrast, x.clip_trim,
                [x.saturation_vector_field0, x.saturation_vector_field1,
                 x.saturation_vector_field2, x.saturation_vector_field3,
                 x.saturation_vector_field4, x.saturation_vector_field5],
                [x.hue_vector_field0, x.hue_vector_field1, x.hue_vector_field2,
                 x.hue_vector_field3, x.hue_vector_field4, x.hue_vector_field5],
            ),
            ExtMetadataBlock::Level9(x) => println!("{prefix}[{i}] L9 len={}", x.length),
            ExtMetadataBlock::Level10(x) => println!(
                "{prefix}[{i}] L10 len={} tid={} max_pq={}",
                x.length, x.target_display_index, x.target_max_pq
            ),
            ExtMetadataBlock::Level11(x) => println!("{prefix}[{i}] L11 content_type={}", x.content_type),
            ExtMetadataBlock::Level254(x) => println!("{prefix}[{i}] L254 dm_mode={} dm_version_index={}", x.dm_mode, x.dm_version_index),
            ExtMetadataBlock::Level255(x) => println!("{prefix}[{i}] L255 dm_run_mode={} dm_run_version={}", x.dm_run_mode, x.dm_run_version),
            other => println!("{prefix}[{i}] level={} (other)", other.level()),
        }
    }
}

fn describe(rpu: &DoviRpu) {
    match &rpu.vdr_dm_data {
        None => println!("no vdr_dm_data"),
        Some(dm) => {
            println!("compressed={} affected_id={} current_id={} scene_refresh={}",
                dm.compressed, dm.affected_dm_metadata_id, dm.current_dm_metadata_id, dm.scene_refresh_flag);
            match &dm.cmv29_metadata {
                None => println!("cmv29_metadata=None"),
                Some(DmData::V29(m)) => {
                    println!("cmv29_metadata=Some(V29) num_ext_blocks={}", m.num_ext_blocks());
                    dump("  v29", m.blocks_ref());
                }
                Some(DmData::V40(_)) => println!("cmv29_metadata=Some(V40)?!"),
            }
            match &dm.cmv40_metadata {
                None => println!("cmv40_metadata=None"),
                Some(DmData::V40(m)) => {
                    println!("cmv40_metadata=Some(V40) num_ext_blocks={}", m.num_ext_blocks());
                    dump("  v40", m.blocks_ref());
                }
                Some(DmData::V29(_)) => println!("cmv40_metadata=Some(V29)?!"),
            }
        }
    }
}

fn write_rpu(path: &str, rpu: &mut DoviRpu) {
    rpu.modified = true;
    let mut enc = rpu.write_hevc_unspec62_nalu().expect("write failed");
    let mut out = vec![0u8, 0, 0, 1];
    out.extend_from_slice(&enc[2..]);
    enc.clear();
    fs::write(path, &out).expect("write file failed");
    println!("wrote {path} ({} bytes)", out.len());
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 3 {
        eprintln!("usage: rpu_harness <inspect|reverse-l8|dup-l2|dup-l8|move-l8> <in.rpu> [args]");
        std::process::exit(2);
    }
    let cmd = args[1].as_str();
    let inp = &args[2];
    let data = fs::read(inp).expect("read failed");
    let mut rpu = DoviRpu::parse_unspec62_nalu(&data).expect("parse failed");
    match cmd {
        "inspect" => describe(&rpu),
        "reverse-l8" => {
            let out = &args[3];
            if let Some(dm) = rpu.vdr_dm_data.as_mut() {
                if let Some(DmData::V40(m)) = dm.cmv40_metadata.as_mut() {
                    let blocks = m.blocks_mut();
                    let mut idx: Vec<usize> = blocks
                        .iter()
                        .enumerate()
                        .filter(|(_, b)| matches!(b, ExtMetadataBlock::Level8(_)))
                        .map(|(i, _)| i)
                        .collect();
                    idx.reverse();
                    let picked: Vec<ExtMetadataBlock> = idx.iter().map(|&i| blocks[i].clone()).collect();
                    for (k, &i) in idx.iter().enumerate() {
                        blocks[i] = picked[k].clone();
                    }
                    println!("reversed L8 block positions {:?}", idx);
                }
            }
            write_rpu(out, &mut rpu);
        }
        "dup-l2" => {
            // args: <in> <out> <target_max_pq>
            let out = &args[3];
            let target: u16 = args[4].parse().unwrap();
            if let Some(dm) = rpu.vdr_dm_data.as_mut() {
                if let Some(DmData::V29(m)) = dm.cmv29_metadata.as_mut() {
                    let src = m
                        .blocks_ref()
                        .iter()
                        .find(|b| matches!(b, ExtMetadataBlock::Level2(x) if x.target_max_pq == target))
                        .cloned();
                    if let Some(ExtMetadataBlock::Level2(mut b)) = src {
                        b.trim_slope = b.trim_slope.wrapping_add(1);
                        m.blocks_mut().push(ExtMetadataBlock::Level2(b));
                        // Keep the appended position (no sort) but fix the
                        // num_ext_blocks field so the bitstream stays valid.
                        let n = m.blocks_ref().len() as u64;
                        m.set_num_ext_blocks(n);
                        println!("duplicated L2 target {target} at end of v29 (slope+1), num_ext_blocks={n}");
                    } else {
                        eprintln!("no L2 with target {target}");
                        std::process::exit(1);
                    }
                }
            }
            write_rpu(out, &mut rpu);
        }
        "dup-l8" => {
            // args: <in> <out> <tid>
            let out = &args[3];
            let tid: u8 = args[4].parse().unwrap();
            if let Some(dm) = rpu.vdr_dm_data.as_mut() {
                if let Some(DmData::V40(m)) = dm.cmv40_metadata.as_mut() {
                    let src = m
                        .blocks_ref()
                        .iter()
                        .find(|b| matches!(b, ExtMetadataBlock::Level8(x) if x.target_display_index == tid))
                        .cloned();
                    if let Some(ExtMetadataBlock::Level8(mut b)) = src {
                        b.trim_slope = b.trim_slope.wrapping_add(1);
                        m.blocks_mut().push(ExtMetadataBlock::Level8(b));
                        let n = m.blocks_ref().len() as u64;
                        m.set_num_ext_blocks(n);
                        println!("duplicated L8 tid {tid} at end of v40 (slope+1), num_ext_blocks={n}");
                    } else {
                        eprintln!("no L8 with tid {tid}");
                        std::process::exit(1);
                    }
                }
            }
            write_rpu(out, &mut rpu);
        }
        "move-l8" => {
            // args: <in> <out> <from_tid> <to_tid>: move block with from_tid to
            // the position of the block with to_tid (swap the two blocks).
            let out = &args[3];
            let from: u8 = args[4].parse().unwrap();
            let to: u8 = args[5].parse().unwrap();
            if let Some(dm) = rpu.vdr_dm_data.as_mut() {
                if let Some(DmData::V40(m)) = dm.cmv40_metadata.as_mut() {
                    let blocks = m.blocks_mut();
                    let fi = blocks.iter().position(|b| matches!(b, ExtMetadataBlock::Level8(x) if x.target_display_index == from));
                    let ti = blocks.iter().position(|b| matches!(b, ExtMetadataBlock::Level8(x) if x.target_display_index == to));
                    if let (Some(fi), Some(ti)) = (fi, ti) {
                        blocks.swap(fi, ti);
                        println!("swapped L8 blocks at positions {fi} (tid {from}) and {ti} (tid {to})");
                    } else {
                        eprintln!("L8 tid not found");
                        std::process::exit(1);
                    }
                }
            }
            write_rpu(out, &mut rpu);
        }
        other => {
            eprintln!("unknown command {other}");
            std::process::exit(2);
        }
    }
}
