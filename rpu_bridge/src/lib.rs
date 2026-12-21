//! Thin flat C ABI over the upstream `dolby_vision` (libdovi) 3.3.2 crate.
//! One NAL in, one purely numeric `repr(C)` struct out; errors are strings.
//! All panics are caught so no unwind crosses the FFI boundary.

use std::ffi::c_char;
use std::panic::{catch_unwind, AssertUnwindSafe};

use dolby_vision::rpu::dovi_rpu::DoviRpu;
use dolby_vision::rpu::extension_metadata::blocks::ExtMetadataBlock;
use dolby_vision::rpu::extension_metadata::{DmData, WithExtMetadataBlocks};

pub const DVT_RPU_OK: i32 = 0;
pub const DVT_RPU_E_ARG: i32 = -1;
pub const DVT_RPU_E_PARSE: i32 = -2;
pub const DVT_RPU_E_PANIC: i32 = -3;

/// Raw RPU metadata for one frame.  Purely numeric, no pointers, no policy.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct DvtRpuInfo {
    pub has_dm: u8,
    pub dm_compressed: u8,
    pub has_l1: u8,
    pub has_l5: u8,
    pub source_min_pq: u16,
    pub source_max_pq: u16,
    pub source_diagonal: u16,
    pub l1_min_pq: u16,
    pub l1_max_pq: u16,
    pub l1_avg_pq: u16,
    pub ycc_to_rgb_coef: [i16; 9],
    pub ycc_to_rgb_offset: [u32; 3],
    pub rgb_to_lms_coef: [i16; 9],
    pub l5_top: u16,
    pub l5_bottom: u16,
    pub l5_left: u16,
    pub l5_right: u16,
    /// Number of CM v2.9 L2 blocks whose target_max_pq is 2081.
    pub l2_2081_count: u32,
    /// Trims of the first 2081 L2 block (neutral zeros when count is 0).
    pub trim_slope: u16,
    pub trim_offset: u16,
    pub trim_power: u16,
    pub trim_chroma_weight: u16,
    pub trim_saturation_gain: u16,
    pub ms_weight: i32,
}

const _: () = {
    assert!(std::mem::size_of::<DvtRpuInfo>() == 96);
    assert!(std::mem::offset_of!(DvtRpuInfo, has_dm) == 0);
    assert!(std::mem::offset_of!(DvtRpuInfo, source_min_pq) == 4);
    assert!(std::mem::offset_of!(DvtRpuInfo, ycc_to_rgb_coef) == 16);
    assert!(std::mem::offset_of!(DvtRpuInfo, ycc_to_rgb_offset) == 36);
    assert!(std::mem::offset_of!(DvtRpuInfo, rgb_to_lms_coef) == 48);
    assert!(std::mem::offset_of!(DvtRpuInfo, l5_top) == 66);
    assert!(std::mem::offset_of!(DvtRpuInfo, l2_2081_count) == 76);
    assert!(std::mem::offset_of!(DvtRpuInfo, trim_slope) == 80);
    assert!(std::mem::offset_of!(DvtRpuInfo, ms_weight) == 92);
};

fn write_err(err: *mut c_char, cap: usize, msg: &str) {
    if err.is_null() || cap == 0 {
        return;
    }
    let bytes = msg.as_bytes();
    let n = bytes.len().min(cap - 1);
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), err as *mut u8, n);
        *err.add(n) = 0;
    }
}

fn describe(nal: &[u8]) -> Result<DvtRpuInfo, String> {
    let rpu = DoviRpu::parse_unspec62_nalu(nal).map_err(|e| format!("{e:#}"))?;
    let mut info = DvtRpuInfo::default();
    if !rpu.header.vdr_dm_metadata_present_flag {
        return Ok(info);
    }
    info.has_dm = 1;
    let dm = match &rpu.vdr_dm_data {
        Some(dm) => dm,
        None => return Ok(info),
    };
    info.dm_compressed = u8::from(dm.compressed);
    info.source_min_pq = dm.source_min_pq;
    info.source_max_pq = dm.source_max_pq;
    info.source_diagonal = dm.source_diagonal;
    info.ycc_to_rgb_coef = [
        dm.ycc_to_rgb_coef0, dm.ycc_to_rgb_coef1, dm.ycc_to_rgb_coef2,
        dm.ycc_to_rgb_coef3, dm.ycc_to_rgb_coef4, dm.ycc_to_rgb_coef5,
        dm.ycc_to_rgb_coef6, dm.ycc_to_rgb_coef7, dm.ycc_to_rgb_coef8,
    ];
    info.ycc_to_rgb_offset = [
        dm.ycc_to_rgb_offset0, dm.ycc_to_rgb_offset1, dm.ycc_to_rgb_offset2,
    ];
    info.rgb_to_lms_coef = [
        dm.rgb_to_lms_coef0, dm.rgb_to_lms_coef1, dm.rgb_to_lms_coef2,
        dm.rgb_to_lms_coef3, dm.rgb_to_lms_coef4, dm.rgb_to_lms_coef5,
        dm.rgb_to_lms_coef6, dm.rgb_to_lms_coef7, dm.rgb_to_lms_coef8,
    ];
    if let Some(DmData::V29(v29)) = &dm.cmv29_metadata {
        for block in v29.blocks_ref() {
            match block {
                ExtMetadataBlock::Level1(b) => {
                    if info.has_l1 == 0 {
                        info.has_l1 = 1;
                        info.l1_min_pq = b.min_pq;
                        info.l1_max_pq = b.max_pq;
                        info.l1_avg_pq = b.avg_pq;
                    }
                }
                ExtMetadataBlock::Level2(b) => {
                    if b.target_max_pq == 2081 {
                        if info.l2_2081_count == 0 {
                            info.trim_slope = b.trim_slope;
                            info.trim_offset = b.trim_offset;
                            info.trim_power = b.trim_power;
                            info.trim_chroma_weight = b.trim_chroma_weight;
                            info.trim_saturation_gain = b.trim_saturation_gain;
                            info.ms_weight = b.ms_weight as i32;
                        }
                        info.l2_2081_count = info.l2_2081_count.saturating_add(1);
                    }
                }
                ExtMetadataBlock::Level5(b) => {
                    if info.has_l5 == 0 {
                        info.has_l5 = 1;
                        info.l5_left = b.active_area_left_offset;
                        info.l5_right = b.active_area_right_offset;
                        info.l5_top = b.active_area_top_offset;
                        info.l5_bottom = b.active_area_bottom_offset;
                    }
                }
                _ => {}
            }
        }
    }
    Ok(info)
}

/// Parse one NAL (start code optional; bytes as stored in RPU.bin).
/// Writes the error message into `err` (`err_cap` bytes) on failure.
///
/// # Safety
/// `nal` must be valid for `len` bytes; `out` valid for one `DvtRpuInfo`;
/// `err` valid for `err_cap` bytes (or null / cap 0).
#[no_mangle]
pub unsafe extern "C" fn dvt_rpu_parse_nal(
    nal: *const u8,
    len: usize,
    out: *mut DvtRpuInfo,
    err: *mut c_char,
    err_cap: usize,
) -> i32 {
    let result = catch_unwind(AssertUnwindSafe(|| -> i32 {
        if nal.is_null() || out.is_null() {
            write_err(err, err_cap, "dvt_rpu_parse_nal: null argument");
            return DVT_RPU_E_ARG;
        }
        if len == 0 {
            write_err(err, err_cap, "dvt_rpu_parse_nal: empty NAL");
            return DVT_RPU_E_PARSE;
        }
        let slice = unsafe { std::slice::from_raw_parts(nal, len) };
        match describe(slice) {
            Ok(info) => {
                unsafe { std::ptr::write(out, info) };
                DVT_RPU_OK
            }
            Err(msg) => {
                write_err(err, err_cap, &msg);
                DVT_RPU_E_PARSE
            }
        }
    }));
    match result {
        Ok(code) => code,
        Err(_) => {
            write_err(err, err_cap, "Rust panic caught inside dvt_rpu_parse_nal");
            DVT_RPU_E_PANIC
        }
    }
}
