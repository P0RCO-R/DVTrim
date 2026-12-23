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

// ===========================================================================
// Bridge v2 (DVTrim 1.2.0): full L2/L8 block lists plus CM v2.9 / v4.0
// container presence.  The legacy `DvtRpuInfo` / `dvt_rpu_parse_nal` above are
// left untouched so 1.1.0 (DEE) callers keep their exact behaviour.
//
// Design reference: DVTrim/docs/v1_2/P1_design.md §3.4, corrected by
// P1_design_review.md (libdovi validate limits: at most 8 L2, at most 5 L8).
// ===========================================================================

/// Maximum L2 blocks kept in `DvtRpuInfoV2::l2`.
/// Matches libdovi 3.3.2 `CmV29DmData::validate` (level2_count <= 8), so
/// `l2_overflow` is unreachable through `parse_unspec62_nalu`; it is kept as a
/// defensive guard in case a future libdovi relaxes the limit.
pub const DVT_RPU_MAX_L2: usize = 8;
/// Maximum L8 blocks kept in `DvtRpuInfoV2::l8`.
/// Matches libdovi 3.3.2 `CmV40DmData::validate` (level8_count <= 5).
pub const DVT_RPU_MAX_L8: usize = 5;

/// One CM v2.9 Level 2 block, in RPU bitstream order.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct DvtL2BlockV2 {
    pub target_max_pq: u16,
    pub trim_slope: u16,
    pub trim_offset: u16,
    pub trim_power: u16,
    pub trim_chroma_weight: u16,
    pub trim_saturation_gain: u16,
    /// 13-bit signed on the wire (libdovi `i16`), validated to [-1, 4095].
    pub ms_weight: i32,
    pub reserved: u32,
}

/// One CM v4.0 Level 8 block, in RPU bitstream order.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct DvtL8BlockV2 {
    pub target_display_index: u8,
    /// Block length in bytes: 10, 12, 13, 19 or 25.  Fields that the length
    /// omits keep the libdovi `Default` values (2048 / 128), not zero.
    pub length: u8,
    pub reserved0: u16,
    pub trim_slope: u16,
    pub trim_offset: u16,
    pub trim_power: u16,
    pub trim_chroma_weight: u16,
    pub trim_saturation_gain: u16,
    /// 12-bit unsigned on the wire.
    pub ms_weight: u16,
    pub target_mid_contrast: u16,
    pub clip_trim: u16,
    pub saturation_vector_field: [u8; 6],
    pub hue_vector_field: [u8; 6],
    pub reserved1: [u8; 4],
}

/// Raw RPU metadata (bridge v2).  Purely numeric, no pointers, no policy.
///
/// `has_dm == 0` (no DM metadata in this frame) returns the all-zero default.
/// When `has_dm == 1`:
///   * `has_v29` / `has_v40` report CM v2.9 / v4.0 container presence;
///   * `l2[]` holds every Level 2 block of the v2.9 container in bitstream
///     order (not sorted), `l8[]` every Level 8 block of the v4.0 container in
///     bitstream order (not sorted);
///   * `l2_count` / `l8_count` are the number of valid entries in `l2[]` /
///     `l8[]` (never greater than `DVT_RPU_MAX_L2` / `DVT_RPU_MAX_L8`);
///     `l2_overflow` / `l8_overflow` is set when further blocks existed and
///     were dropped.  With the current libdovi limits overflow is unreachable.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct DvtRpuInfoV2 {
    pub has_dm: u8,
    pub dm_compressed: u8,
    pub has_v29: u8,
    pub has_v40: u8,
    pub has_l1: u8,
    pub l1_count: u8,
    pub has_l5: u8,
    pub l5_count: u8,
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
    pub l2_count: u32,
    pub l8_count: u32,
    pub l2_overflow: u8,
    pub l8_overflow: u8,
    pub affected_dm_metadata_id: u32,
    pub current_dm_metadata_id: u32,
    pub scene_refresh_flag: u32,
    pub l2: [DvtL2BlockV2; DVT_RPU_MAX_L2],
    pub l8: [DvtL8BlockV2; DVT_RPU_MAX_L8],
}

const _: () = {
    assert!(std::mem::size_of::<DvtL2BlockV2>() == 20);
    assert!(std::mem::offset_of!(DvtL2BlockV2, target_max_pq) == 0);
    assert!(std::mem::offset_of!(DvtL2BlockV2, ms_weight) == 12);
    assert!(std::mem::offset_of!(DvtL2BlockV2, reserved) == 16);

    assert!(std::mem::size_of::<DvtL8BlockV2>() == 36);
    assert!(std::mem::offset_of!(DvtL8BlockV2, target_display_index) == 0);
    assert!(std::mem::offset_of!(DvtL8BlockV2, length) == 1);
    assert!(std::mem::offset_of!(DvtL8BlockV2, trim_slope) == 4);
    assert!(std::mem::offset_of!(DvtL8BlockV2, ms_weight) == 14);
    assert!(std::mem::offset_of!(DvtL8BlockV2, target_mid_contrast) == 16);
    assert!(std::mem::offset_of!(DvtL8BlockV2, clip_trim) == 18);
    assert!(std::mem::offset_of!(DvtL8BlockV2, saturation_vector_field) == 20);
    assert!(std::mem::offset_of!(DvtL8BlockV2, hue_vector_field) == 26);
    assert!(std::mem::offset_of!(DvtL8BlockV2, reserved1) == 32);

    assert!(std::mem::size_of::<DvtRpuInfoV2>() == 444);
    assert!(std::mem::align_of::<DvtRpuInfoV2>() == 4);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, has_dm) == 0);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, has_l1) == 4);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, source_min_pq) == 8);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l1_min_pq) == 14);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, ycc_to_rgb_coef) == 20);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, ycc_to_rgb_offset) == 40);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, rgb_to_lms_coef) == 52);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l5_top) == 70);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l2_count) == 80);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l8_count) == 84);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l2_overflow) == 88);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l8_overflow) == 89);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, affected_dm_metadata_id) == 92);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, current_dm_metadata_id) == 96);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, scene_refresh_flag) == 100);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l2) == 104);
    assert!(std::mem::offset_of!(DvtRpuInfoV2, l8) == 264);
};

fn describe_v2(nal: &[u8]) -> Result<DvtRpuInfoV2, String> {
    let rpu = DoviRpu::parse_unspec62_nalu(nal).map_err(|e| format!("{e:#}"))?;
    let mut info = DvtRpuInfoV2::default();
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
    // libdovi validate bounds affected_dm_metadata_id <= 15; current id and
    // scene_refresh_flag are unbounded ue(v).  Clamp to u32::MAX so an
    // out-of-range value can never wrap; such values are not produced by
    // dovi_tool and were never observed.
    info.affected_dm_metadata_id = u32::try_from(dm.affected_dm_metadata_id).unwrap_or(u32::MAX);
    info.current_dm_metadata_id = u32::try_from(dm.current_dm_metadata_id).unwrap_or(u32::MAX);
    info.scene_refresh_flag = u32::try_from(dm.scene_refresh_flag).unwrap_or(u32::MAX);

    // Container presence (parse always builds V29 in cmv29_metadata and V40 in
    // cmv40_metadata; a mismatched variant cannot come out of the parser).
    info.has_v29 = u8::from(dm.cmv29_metadata.is_some());
    info.has_v40 = u8::from(dm.cmv40_metadata.is_some());

    if let Some(DmData::V29(v29)) = &dm.cmv29_metadata {
        for block in v29.blocks_ref() {
            match block {
                ExtMetadataBlock::Level1(b) => {
                    info.l1_count = info.l1_count.saturating_add(1);
                    if info.has_l1 == 0 {
                        info.has_l1 = 1;
                        info.l1_min_pq = b.min_pq;
                        info.l1_max_pq = b.max_pq;
                        info.l1_avg_pq = b.avg_pq;
                    }
                }
                ExtMetadataBlock::Level2(b) => {
                    if (info.l2_count as usize) < DVT_RPU_MAX_L2 {
                        info.l2[info.l2_count as usize] = DvtL2BlockV2 {
                            target_max_pq: b.target_max_pq,
                            trim_slope: b.trim_slope,
                            trim_offset: b.trim_offset,
                            trim_power: b.trim_power,
                            trim_chroma_weight: b.trim_chroma_weight,
                            trim_saturation_gain: b.trim_saturation_gain,
                            ms_weight: b.ms_weight as i32,
                            reserved: 0,
                        };
                        info.l2_count += 1;
                    } else {
                        info.l2_overflow = 1;
                    }
                }
                ExtMetadataBlock::Level5(b) => {
                    info.l5_count = info.l5_count.saturating_add(1);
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

    if let Some(DmData::V40(v40)) = &dm.cmv40_metadata {
        for block in v40.blocks_ref() {
            if let ExtMetadataBlock::Level8(b) = block {
                if (info.l8_count as usize) < DVT_RPU_MAX_L8 {
                    info.l8[info.l8_count as usize] = DvtL8BlockV2 {
                        target_display_index: b.target_display_index,
                        // Length is a byte count; real values are 10/12/13/19/25.
                        // Clamp >255 so the extras-presence checks (>10/>12/>13/>19)
                        // stay true; never observed above 25.
                        length: b.length.min(255) as u8,
                        reserved0: 0,
                        trim_slope: b.trim_slope,
                        trim_offset: b.trim_offset,
                        trim_power: b.trim_power,
                        trim_chroma_weight: b.trim_chroma_weight,
                        trim_saturation_gain: b.trim_saturation_gain,
                        ms_weight: b.ms_weight,
                        target_mid_contrast: b.target_mid_contrast,
                        clip_trim: b.clip_trim,
                        saturation_vector_field: [
                            b.saturation_vector_field0, b.saturation_vector_field1,
                            b.saturation_vector_field2, b.saturation_vector_field3,
                            b.saturation_vector_field4, b.saturation_vector_field5,
                        ],
                        hue_vector_field: [
                            b.hue_vector_field0, b.hue_vector_field1,
                            b.hue_vector_field2, b.hue_vector_field3,
                            b.hue_vector_field4, b.hue_vector_field5,
                        ],
                        reserved1: [0; 4],
                    };
                    info.l8_count += 1;
                } else {
                    info.l8_overflow = 1;
                }
            }
        }
    }

    Ok(info)
}

/// Bridge v2: parse one NAL and fill `DvtRpuInfoV2`.
///
/// Same contract as `dvt_rpu_parse_nal` (start code optional, CRC validated by
/// libdovi, `{e:#}` error text, panics caught).  `out` is only written on
/// success.  Returns `DVT_RPU_OK`, `DVT_RPU_E_ARG`, `DVT_RPU_E_PARSE` or
/// `DVT_RPU_E_PANIC`.
///
/// # Safety
/// `nal` must be valid for `len` bytes; `out` valid for one `DvtRpuInfoV2`;
/// `err` valid for `err_cap` bytes (or null / cap 0).
#[no_mangle]
pub unsafe extern "C" fn dvt_rpu_parse_nal_v2(
    nal: *const u8,
    len: usize,
    out: *mut DvtRpuInfoV2,
    err: *mut c_char,
    err_cap: usize,
) -> i32 {
    let result = catch_unwind(AssertUnwindSafe(|| -> i32 {
        if nal.is_null() || out.is_null() {
            write_err(err, err_cap, "dvt_rpu_parse_nal_v2: null argument");
            return DVT_RPU_E_ARG;
        }
        if len == 0 {
            write_err(err, err_cap, "dvt_rpu_parse_nal_v2: empty NAL");
            return DVT_RPU_E_PARSE;
        }
        let slice = unsafe { std::slice::from_raw_parts(nal, len) };
        match describe_v2(slice) {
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
            write_err(err, err_cap, "Rust panic caught inside dvt_rpu_parse_nal_v2");
            DVT_RPU_E_PANIC
        }
    }
}
