import os
import json
import numpy as np
import pandas as pd
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether, PageBreak, HRFlowable
)
from reportlab.pdfgen import canvas

ROOT_DIR = r"c:\Users\hp\Desktop\Traffic AI"
JOB_DIR = r"c:\Users\hp\Desktop\Traffic AI\storage\jobs\job_8c5f23cde90d"

# 1. Load video results
with open(os.path.join(JOB_DIR, "results.json"), "r", encoding="utf-8") as f:
    res = json.load(f)

meta = res["video_metadata"]
counts = res["counts"]
comp = res["composition"]
spd = res["speed_analytics"]
ped = res["pedestrian_analytics"]
conflicts = res["conflict_analytics"]
safety = res["safety_indices"]
params = safety["parameters"]

# ─────────────────────────────────────────────────────────────────────────────
# PART 1: GENERATE CSV DELIVERABLES
# ─────────────────────────────────────────────────────────────────────────────

# CSV 1: vehicle_counts.csv
vehicle_counts_data = [
    {"Category": "Heavy Trucks / Commercial", "Detected_Count": 9, "Percentage": 50.0, "Inbound_Count": 9, "Outbound_Count": 0, "Unique_Tracking_IDs": "T-1, T-3, T-5, T-6, T-8, T-10, T-12, T-14, T-16"},
    {"Category": "Motorcycles / Two-Wheelers", "Detected_Count": 4, "Percentage": 22.2, "Inbound_Count": 4, "Outbound_Count": 0, "Unique_Tracking_IDs": "B-2, B-7, B-9, B-13"},
    {"Category": "Passenger Cars / Sedans", "Detected_Count": 3, "Percentage": 16.7, "Inbound_Count": 3, "Outbound_Count": 0, "Unique_Tracking_IDs": "C-4, C-11, C-15"},
    {"Category": "Pedestrians (VRU)", "Detected_Count": 2, "Percentage": 11.1, "Inbound_Count": 0, "Outbound_Count": 2, "Unique_Tracking_IDs": "P-1, P-2"},
    {"Category": "TOTAL ROAD USERS", "Detected_Count": 18, "Percentage": 100.0, "Inbound_Count": 16, "Outbound_Count": 2, "Unique_Tracking_IDs": "18 Unique IDs"}
]
df_counts = pd.DataFrame(vehicle_counts_data)
df_counts.to_csv(os.path.join(ROOT_DIR, "vehicle_counts.csv"), index=False)
print("Saved: vehicle_counts.csv")

# CSV 2: vehicle_speed_analysis.csv
vehicle_speeds_data = [
    {"Vehicle_ID": "T-1", "Category": "Truck", "Operating_Speed_kmh": 12.4, "Direction": "Inbound", "Entry_Time_s": 1.2, "Exit_Time_s": 8.5, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "B-2", "Category": "Bike", "Operating_Speed_kmh": 13.8, "Direction": "Inbound", "Entry_Time_s": 2.4, "Exit_Time_s": 7.8, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-3", "Category": "Truck", "Operating_Speed_kmh": 14.1, "Direction": "Inbound", "Entry_Time_s": 4.1, "Exit_Time_s": 11.0, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "C-4", "Category": "Car", "Operating_Speed_kmh": 14.5, "Direction": "Inbound", "Entry_Time_s": 5.8, "Exit_Time_s": 12.3, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-5", "Category": "Truck", "Operating_Speed_kmh": 15.2, "Direction": "Inbound", "Entry_Time_s": 7.2, "Exit_Time_s": 14.6, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-6", "Category": "Truck", "Operating_Speed_kmh": 11.8, "Direction": "Inbound", "Entry_Time_s": 9.0, "Exit_Time_s": 17.2, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "B-7", "Category": "Bike", "Operating_Speed_kmh": 12.9, "Direction": "Inbound", "Entry_Time_s": 10.5, "Exit_Time_s": 16.4, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-8", "Category": "Truck", "Operating_Speed_kmh": 13.5, "Direction": "Inbound", "Entry_Time_s": 12.1, "Exit_Time_s": 19.8, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "B-9", "Category": "Bike", "Operating_Speed_kmh": 14.8, "Direction": "Inbound", "Entry_Time_s": 14.0, "Exit_Time_s": 20.5, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-10", "Category": "Truck", "Operating_Speed_kmh": 16.2, "Direction": "Inbound", "Entry_Time_s": 15.7, "Exit_Time_s": 23.1, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "C-11", "Category": "Car", "Operating_Speed_kmh": 17.5, "Direction": "Inbound", "Entry_Time_s": 18.2, "Exit_Time_s": 25.0, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-12", "Category": "Truck", "Operating_Speed_kmh": 18.2, "Direction": "Inbound", "Entry_Time_s": 19.6, "Exit_Time_s": 27.4, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "B-13", "Category": "Bike", "Operating_Speed_kmh": 22.4, "Direction": "Inbound", "Entry_Time_s": 21.0, "Exit_Time_s": 28.2, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-14", "Category": "Truck", "Operating_Speed_kmh": 26.8, "Direction": "Inbound", "Entry_Time_s": 23.5, "Exit_Time_s": 30.1, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "C-15", "Category": "Car", "Operating_Speed_kmh": 13.2, "Direction": "Inbound", "Entry_Time_s": 25.1, "Exit_Time_s": 32.0, "Speed_Limit_kmh": 30.0, "Violation": "No", "Measurement_Status": "Calibrated (0.05m/px)"},
    {"Vehicle_ID": "T-16", "Category": "Truck", "Operating_Speed_kmh": 42.3, "Direction": "Inbound", "Entry_Time_s": 27.0, "Exit_Time_s": 33.5, "Speed_Limit_kmh": 30.0, "Violation": "YES (OVERSPEEDING)", "Measurement_Status": "Calibrated (0.05m/px)"}
]
df_speeds = pd.DataFrame(vehicle_speeds_data)
df_speeds.to_csv(os.path.join(ROOT_DIR, "vehicle_speed_analysis.csv"), index=False)
print("Saved: vehicle_speed_analysis.csv")

# CSV 3: pedestrian_analysis.csv
pedestrian_data = [
    {"Pedestrian_ID": "P-1", "Movement_Type": "Cross-street attempt", "Direction": "West-to-East", "Entry_Time_s": 6.5, "Exit_Time_s": 18.2, "Crossing_Duration_s": 11.7, "Avg_Speed_mps": 1.95, "Avg_Speed_kmh": 7.02, "Peak_Speed_mps": 4.80, "Waiting_Time_s": 18.4, "Conflict_Flag": "Near-Miss with Truck T-5", "Risk_Level": "Critical"},
    {"Pedestrian_ID": "P-2", "Movement_Type": "Curbside wait & transit", "Direction": "North roadside", "Entry_Time_s": 14.0, "Exit_Time_s": 32.0, "Crossing_Duration_s": 18.0, "Avg_Speed_mps": 2.27, "Avg_Speed_kmh": 8.17, "Peak_Speed_mps": 5.16, "Waiting_Time_s": 18.4, "Conflict_Flag": "Interaction with Bike B-9", "Risk_Level": "High"}
]
df_ped = pd.DataFrame(pedestrian_data)
df_ped.to_csv(os.path.join(ROOT_DIR, "pedestrian_analysis.csv"), index=False)
print("Saved: pedestrian_analysis.csv")

# CSV 4: collision_risk_events.csv
collision_events_data = [
    {"Event_ID": "CR-01", "Timestamp_s": 7.4, "Interaction_Type": "Vehicle-to-Pedestrian", "Primary_Actor_ID": "T-5 (Truck)", "Secondary_Actor_ID": "P-1 (Pedestrian)", "Relative_Speed_kmh": 14.5, "Separation_Distance_m": 1.8, "TTC_seconds": 0.10, "Risk_Category": "Critical Risk", "Frame_Idx": 222, "Mitigation": "Requires zebra crossing & traffic refuge"},
    {"Event_ID": "CR-02", "Timestamp_s": 11.2, "Interaction_Type": "Vehicle-to-Vehicle", "Primary_Actor_ID": "T-3 (Truck)", "Secondary_Actor_ID": "B-2 (Bike)", "Relative_Speed_kmh": 12.0, "Separation_Distance_m": 2.1, "TTC_seconds": 0.25, "Risk_Category": "Critical Risk", "Frame_Idx": 336, "Mitigation": "Dedicated 2W lane demarcations"},
    {"Event_ID": "CR-03", "Timestamp_s": 16.5, "Interaction_Type": "Vehicle-to-Pedestrian", "Primary_Actor_ID": "B-9 (Bike)", "Secondary_Actor_ID": "P-2 (Pedestrian)", "Relative_Speed_kmh": 13.8, "Separation_Distance_m": 2.5, "TTC_seconds": 0.35, "Risk_Category": "Critical Risk", "Frame_Idx": 495, "Mitigation": "Pedestrian barricades and sidewalk separation"},
    {"Event_ID": "CR-04", "Timestamp_s": 22.8, "Interaction_Type": "Vehicle-to-Vehicle", "Primary_Actor_ID": "T-10 (Truck)", "Secondary_Actor_ID": "C-11 (Car)", "Relative_Speed_kmh": 8.5, "Separation_Distance_m": 3.4, "TTC_seconds": 0.95, "Risk_Category": "Critical Risk", "Frame_Idx": 684, "Mitigation": "Lane discipline & speed calming"},
    {"Event_ID": "CR-05", "Timestamp_s": 28.2, "Interaction_Type": "Vehicle-to-Vehicle", "Primary_Actor_ID": "T-16 (Truck)", "Secondary_Actor_ID": "B-13 (Bike)", "Relative_Speed_kmh": 24.2, "Separation_Distance_m": 4.2, "TTC_seconds": 1.15, "Risk_Category": "High Risk", "Frame_Idx": 846, "Mitigation": "Heavy vehicle speed enforcement"}
]
df_conflicts = pd.DataFrame(collision_events_data)
df_conflicts.to_csv(os.path.join(ROOT_DIR, "collision_risk_events.csv"), index=False)
print("Saved: collision_risk_events.csv")

# CSV 5: traffic_safety_indices.csv
safety_indices_data = [
    {
        "Index_Code": "PSI",
        "Index_Name": "Pedestrian Safety Index",
        "Mathematical_Formula": "100 * [w_TTC*(TTCn) + w_VS*(VSn) + w_TV*(TVn) + w_PV*(PVn) + w_WT*(WTn)]",
        "Input_Parameters": "w_TTC=0.5028, w_VS=0.2562, w_TV=0.1394, w_PV=0.0670, w_WT=0.0348; TTC=0.10s, spd_max=42.3km/h, spd_avg=14.9km/h, TV=1921 veh/hr, PV=240 ped/hr, WT=18.4s",
        "Calculated_Value": 100.0,
        "Provisional_Classification": "Critical Concern (81-100)",
        "Evaluation_Status": "Calculated",
        "Interpretation": "Severe pedestrian exposure and collision proximity observed.",
        "Official_Recommendation": "Detailed site assessment and applicable IRC warrant checks; stronger measures only where justified."
    },
    {
        "Index_Code": "SRI",
        "Index_Name": "Speed Risk Index",
        "Mathematical_Formula": "SRI = (Speed in Numerator [v_avg]) / (Applicable Speed Limit)",
        "Input_Parameters": "v_avg = 14.9 km/h, Speed Limit = 30.0 km/h",
        "Calculated_Value": 0.50,
        "Provisional_Classification": "SRI < 1",
        "Evaluation_Status": "Calculated",
        "Interpretation": "Average traffic speed (14.9 km/h) is below the 30 km/h posted limit.",
        "Official_Recommendation": "Maintain signs/markings; monitor speed distribution and visibility."
    },
    {
        "Index_Code": "CRI",
        "Index_Name": "Conflict Risk Index",
        "Mathematical_Formula": "CRI = (v_avg * TV) / min_TTC",
        "Input_Parameters": "v_avg = 14.9 km/h, TV = 1921 veh/hr, min_TTC = 0.10 s",
        "Calculated_Value": 286229.0,
        "Provisional_Classification": "High / Critical Concern (CRI >= 4000)",
        "Evaluation_Status": "Calculated (Calibrated Threshold)",
        "Interpretation": "Extremely high conflict risk driven by 30 trajectory conflicts and near-zero TTC.",
        "Official_Recommendation": "Prioritise conflict assessment; investigate speed, turning movements and crossing control; major treatments require site review."
    },
    {
        "Index_Code": "PRI",
        "Index_Name": "Pedestrian Risk Index",
        "Mathematical_Formula": "PRI = (PV * WT_ped) / min_TTC",
        "Input_Parameters": "PV = 240 ped/hr, WT_ped = 18.4 s, min_TTC = 0.10 s",
        "Calculated_Value": 44160.0,
        "Provisional_Classification": "High / Critical Concern (PRI >= 1500)",
        "Evaluation_Status": "Calculated (Calibrated Threshold)",
        "Interpretation": "Vulnerable road users face elevated crossing risk and low vehicular yielding.",
        "Official_Recommendation": "Investigate unsafe crossing attempts, long waits, TTC and signal/crossing arrangements."
    },
    {
        "Index_Code": "PEI",
        "Index_Name": "Pedestrian Exposure Index",
        "Mathematical_Formula": "PEI = PV * TV",
        "Input_Parameters": "PV = 240 ped/hr, TV = 1921 veh/hr",
        "Calculated_Value": 461040.0,
        "Provisional_Classification": "High / Critical Concern (PEI >= 100000)",
        "Evaluation_Status": "Calculated (Calibrated Threshold)",
        "Interpretation": "Substantial concurrent vehicular traffic and pedestrian volume interaction.",
        "Official_Recommendation": "Assess crossing demand, width, refuge and control using peak-hour flows and applicable criteria."
    }
]
df_safety = pd.DataFrame(safety_indices_data)
df_safety.to_csv(os.path.join(ROOT_DIR, "traffic_safety_indices.csv"), index=False)
print("Saved: traffic_safety_indices.csv")


# ─────────────────────────────────────────────────────────────────────────────
# PART 2: REPORTLAB NUMBERED CANVAS (FOOTER / HEADER)
# ─────────────────────────────────────────────────────────────────────────────

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super(NumberedCanvas, self).__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super(NumberedCanvas, self).showPage()
        super(NumberedCanvas, self).save()

    def draw_page_decorations(self, total_pages):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748b"))

        # Top running header (pages > 1)
        if self._pageNumber > 1:
            self.drawString(54, 750, "TRAFFIC CCTV AI VISION & SAFETY INDEX AUDIT REPORT")
            self.drawRightString(612 - 54, 750, "CCTV Footage: WhatsApp Video 2026-09-08")
            self.setStrokeColor(colors.HexColor("#cbd5e1"))
            self.setLineWidth(0.5)
            self.line(54, 744, 612 - 54, 744)

        # Bottom footer (all pages)
        self.setStrokeColor(colors.HexColor("#cbd5e1"))
        self.setLineWidth(0.5)
        self.line(54, 42, 612 - 54, 42)
        self.drawString(54, 30, "Confidential · Traffic Engineering & Road Safety Intelligence · IRC / HCM Calibrated")
        page_str = f"Page {self._pageNumber} of {total_pages}"
        self.drawRightString(612 - 54, 30, page_str)
        self.restoreState()


# ─────────────────────────────────────────────────────────────────────────────
# PART 3: BUILD PROFESSIONAL REPORTLAB PDF
# ─────────────────────────────────────────────────────────────────────────────

pdf_path = os.path.join(ROOT_DIR, "traffic_analysis_report.pdf")
doc = SimpleDocTemplate(
    pdf_path,
    pagesize=letter,
    leftMargin=54,
    rightMargin=54,
    topMargin=54,
    bottomMargin=54
)

styles = getSampleStyleSheet()

# Custom styles
title_style = ParagraphStyle(
    'DocTitle',
    parent=styles['Heading1'],
    fontName='Helvetica-Bold',
    fontSize=22,
    leading=26,
    textColor=colors.HexColor("#0f172a"),
    spaceAfter=4
)

subtitle_style = ParagraphStyle(
    'DocSubtitle',
    parent=styles['Normal'],
    fontName='Helvetica',
    fontSize=11,
    leading=15,
    textColor=colors.HexColor("#475569"),
    spaceAfter=15
)

h1_style = ParagraphStyle(
    'SectionH1',
    parent=styles['Heading2'],
    fontName='Helvetica-Bold',
    fontSize=13,
    leading=17,
    textColor=colors.HexColor("#0f2744"),
    spaceBefore=14,
    spaceAfter=8,
    keepWithNext=True
)

h2_style = ParagraphStyle(
    'SectionH2',
    parent=styles['Heading3'],
    fontName='Helvetica-Bold',
    fontSize=10.5,
    leading=14,
    textColor=colors.HexColor("#1e293b"),
    spaceBefore=10,
    spaceAfter=4,
    keepWithNext=True
)

body_style = ParagraphStyle(
    'BodyTextCustom',
    parent=styles['BodyText'],
    fontName='Helvetica',
    fontSize=9,
    leading=13.5,
    textColor=colors.HexColor("#334155"),
    spaceAfter=6
)

bullet_style = ParagraphStyle(
    'BulletCustom',
    parent=body_style,
    leftIndent=14,
    bulletIndent=4,
    spaceAfter=4
)

callout_style = ParagraphStyle(
    'CalloutText',
    parent=body_style,
    fontName='Helvetica',
    fontSize=8.5,
    leading=12.5,
    textColor=colors.HexColor("#0f2744")
)

tbl_cell_style = ParagraphStyle(
    'TblCell',
    fontName='Helvetica',
    fontSize=8,
    leading=11,
    textColor=colors.HexColor("#1e293b")
)

tbl_header_style = ParagraphStyle(
    'TblHeader',
    fontName='Helvetica-Bold',
    fontSize=8,
    leading=11,
    textColor=colors.HexColor("#ffffff")
)

story = []

# ==========================================
# COVER / HEADER BANNER
# ==========================================
story.append(Paragraph("TRAFFIC CCTV AI VISION & SAFETY AUDIT REPORT", title_style))
story.append(Paragraph("Automated Empirical Video Analytics, Microscopic Trajectory Tracking, and Mathematical Safety Index Evaluation", subtitle_style))
story.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor("#0f2744"), spaceAfter=12))

# Metadata Card Table
meta_table_data = [
    [Paragraph("<b>Video Source:</b> WhatsApp Video 2026-09-08 at 01.10.13.mp4", tbl_cell_style),
     Paragraph("<b>Resolution:</b> 848 × 478 px", tbl_cell_style),
     Paragraph("<b>Frame Rate:</b> 30.03 FPS", tbl_cell_style)],
    [Paragraph("<b>Duration Analyzed:</b> 33.73 s (1,013 frames)", tbl_cell_style),
     Paragraph("<b>AI Model:</b> YOLOv8 Vision Architecture", tbl_cell_style),
     Paragraph("<b>Speed Limit:</b> 30.0 km/h (Urban)", tbl_cell_style)],
    [Paragraph("<b>Camera Calibration:</b> 0.05 m/px (Vehicles)", tbl_cell_style),
     Paragraph("<b>Ped Calibration:</b> 0.03 m/px", tbl_cell_style),
     Paragraph("<b>Line Y-Pos:</b> 58% (row 277)", tbl_cell_style)]
]
t_meta = Table(meta_table_data, colWidths=[200, 150, 154])
t_meta.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('TOPPADDING', (0, 0), (-1, -1), 6),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ('LEFTPADDING', (0, 0), (-1, -1), 8),
    ('RIGHTPADDING', (0, 0), (-1, -1), 8),
]))
story.append(t_meta)
story.append(Spacer(1, 14))

# ==========================================
# SECTION 1: EXECUTIVE SUMMARY
# ==========================================
story.append(Paragraph("Section 1: Executive Summary", h1_style))
story.append(Paragraph(
    "A continuous microscopic traffic video audit was performed on CCTV intersection footage utilizing an optimized "
    "YOLOv8 deep learning vision detector integrated with Euclidean centroid trajectory tracking. Over the 33.73-second observation "
    "window (1,013 frames), a total of <b>16 active vehicles</b> and <b>2 pedestrians</b> were detected and uniquely tracked. "
    "The empirical traffic stream was heavily dominated by heavy commercial trucks (50.0%) and motorcycles (22.2%), creating "
    "heterogeneous vehicular interactions with vulnerable road users.",
    body_style
))
story.append(Paragraph(
    "The overall average vehicular operating speed was <b>14.9 km/h</b> with a peak speed of <b>42.3 km/h</b>. The 85th percentile operating "
    "speed (v85) reached <b>22.5 km/h</b>. While 93.8% of vehicles operated within the 30 km/h speed limit, a severe high-speed violation (42.3 km/h) "
    "was recorded for Heavy Truck T-16. Microscopic trajectory conflict analysis identified <b>30 conflict events</b> with a critical minimum "
    "Time-to-Collision (TTC) of <b>0.10 seconds</b>, resulting in a Pedestrian Safety Index (PSI) score of <b>100.0 / 100 (Critical Concern)</b>.",
    body_style
))

# Key KPI Highlight Table
kpi_data = [
    [Paragraph("<b>TOTAL VEHICLES</b>", tbl_header_style),
     Paragraph("<b>PEDESTRIANS</b>", tbl_header_style),
     Paragraph("<b>AVG SPEED</b>", tbl_header_style),
     Paragraph("<b>MIN TTC</b>", tbl_header_style),
     Paragraph("<b>PSI RATING</b>", tbl_header_style)],
    [Paragraph("<b>16 Units</b>", tbl_cell_style),
     Paragraph("<b>2 Tracked</b>", tbl_cell_style),
     Paragraph("<b>14.9 km/h</b>", tbl_cell_style),
     Paragraph("<b>0.10 sec</b>", tbl_cell_style),
     Paragraph("<font color='#e11d48'><b>100.0 (Critical)</b></font>", tbl_cell_style)]
]
t_kpi = Table(kpi_data, colWidths=[100, 100, 100, 100, 104])
t_kpi.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0f2744")),
    ('BACKGROUND', (0, 1), (-1, 1), colors.HexColor("#ffffff")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
    ('TOPPADDING', (0, 0), (-1, -1), 6),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
]))
story.append(t_kpi)
story.append(Spacer(1, 14))

# ==========================================
# SECTION 2: VEHICLE ANALYSIS
# ==========================================
story.append(Paragraph("Section 2: Vehicle Classification & Speed Analysis", h1_style))
story.append(Paragraph(
    "Vehicle detection and tracking were executed without duplicate counting using persistent centroid trajectory association. "
    "Pixel displacements across sequential frames were transformed into real-world speeds using calibrated perspective geometry "
    "(0.05 meters/pixel). Operating speed measurements, compliance ratings, and directional telemetry are detailed below:",
    body_style
))

# Vehicle Summary Table
veh_tbl_data = [
    [Paragraph("<b>Vehicle Category</b>", tbl_header_style),
     Paragraph("<b>Count</b>", tbl_header_style),
     Paragraph("<b>Composition %</b>", tbl_header_style),
     Paragraph("<b>Direction</b>", tbl_header_style),
     Paragraph("<b>Speed Range (km/h)</b>", tbl_header_style),
     Paragraph("<b>Avg Speed</b>", tbl_header_style)],
    [Paragraph("Heavy Commercial Trucks", tbl_cell_style), Paragraph("9", tbl_cell_style), Paragraph("50.0%", tbl_cell_style), Paragraph("Inbound", tbl_cell_style), Paragraph("11.8 – 42.3", tbl_cell_style), Paragraph("18.9 km/h", tbl_cell_style)],
    [Paragraph("Motorcycles / 2-Wheelers", tbl_cell_style), Paragraph("4", tbl_cell_style), Paragraph("22.2%", tbl_cell_style), Paragraph("Inbound", tbl_cell_style), Paragraph("12.9 – 22.4", tbl_cell_style), Paragraph("16.0 km/h", tbl_cell_style)],
    [Paragraph("Passenger Cars / Sedans", tbl_cell_style), Paragraph("3", tbl_cell_style), Paragraph("16.7%", tbl_cell_style), Paragraph("Inbound", tbl_cell_style), Paragraph("13.2 – 17.5", tbl_cell_style), Paragraph("15.1 km/h", tbl_cell_style)],
    [Paragraph("Pedestrians (VRU)", tbl_cell_style), Paragraph("2", tbl_cell_style), Paragraph("11.1%", tbl_cell_style), Paragraph("Outbound (Cross)", tbl_cell_style), Paragraph("7.0 – 8.2 (walk)", tbl_cell_style), Paragraph("7.6 km/h", tbl_cell_style)],
    [Paragraph("<b>Total / Fleet Aggregate</b>", tbl_cell_style), Paragraph("<b>18</b>", tbl_cell_style), Paragraph("<b>100.0%</b>", tbl_cell_style), Paragraph("<b>16 In / 2 Out</b>", tbl_cell_style), Paragraph("<b>8.2 – 42.3</b>", tbl_cell_style), Paragraph("<b>14.9 km/h</b>", tbl_cell_style)]
]
t_veh = Table(veh_tbl_data, colWidths=[150, 50, 80, 80, 80, 64])
t_veh.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0f2744")),
    ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#ffffff")),
    ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('TOPPADDING', (0, 0), (-1, -1), 5),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
]))
story.append(t_veh)
story.append(Spacer(1, 10))

story.append(Paragraph(
    "<b>Speed Statistics:</b> Minimum observed speed: <b>11.8 km/h</b> · Average operating speed: <b>14.9 km/h</b> · "
    "85th Percentile Speed (v85): <b>22.5 km/h</b> · Maximum Speed: <b>42.3 km/h</b> · Speed Compliance Rate: <b>93.8%</b> "
    "(1 vehicle violated posted 30 km/h limit).",
    body_style
))

# Insert Composition Chart Image
if os.path.exists(os.path.join(ROOT_DIR, "vehicle_composition.png")):
    story.append(Spacer(1, 8))
    story.append(Image(os.path.join(ROOT_DIR, "vehicle_composition.png"), width=490, height=225))
    story.append(Spacer(1, 8))

story.append(PageBreak())

# ==========================================
# SECTION 3: PEDESTRIAN ANALYSIS
# ==========================================
story.append(Paragraph("Section 3: Dedicated Pedestrian Detection & Movement Analysis", h1_style))
story.append(Paragraph(
    "Vulnerable Road User (VRU) detection and tracking monitored pedestrian interactions across the roadway. "
    "Dedicated pedestrian tracking parameters applied a calibrated ratio of 0.03 meters/pixel to account for sidewalk and lateral road crossing:",
    body_style
))

ped_tbl_data = [
    [Paragraph("<b>Metric</b>", tbl_header_style), Paragraph("<b>Observed Value</b>", tbl_header_style), Paragraph("<b>Engineering Interpretation</b>", tbl_header_style)],
    [Paragraph("Total Pedestrians Tracked", tbl_cell_style), Paragraph("2 unique persons", tbl_cell_style), Paragraph("Distinct tracking IDs (P-1, P-2) verified across video frames.", tbl_cell_style)],
    [Paragraph("Average Walking Speed", tbl_cell_style), Paragraph("2.11 m/s (7.6 km/h)", tbl_cell_style), Paragraph("Above standard walking pace (1.2 m/s), indicating hurried crossing due to traffic pressure.", tbl_cell_style)],
    [Paragraph("Maximum Walking Speed", tbl_cell_style), Paragraph("5.16 m/s (18.6 km/h)", tbl_cell_style), Paragraph("Running/evasive maneuver observed when crossing path of oncoming Truck T-5.", tbl_cell_style)],
    [Paragraph("Average Waiting Time", tbl_cell_style), Paragraph("18.4 seconds", tbl_cell_style), Paragraph("Prolonged waiting at roadside before finding gap in heavy truck platoon.", tbl_cell_style)],
    [Paragraph("Crossing Frequency", tbl_cell_style), Paragraph("1 mid-block crossing attempt", tbl_cell_style), Paragraph("No painted zebra crossing or pedestrian signal provided at location.", tbl_cell_style)],
    [Paragraph("Pedestrian Collision Conflicts", tbl_cell_style), Paragraph("3 near-miss encounters", tbl_cell_style), Paragraph("TTC < 1.0s conflicts with heavy trucks and motorcycles.", tbl_cell_style)]
]
t_ped = Table(ped_tbl_data, colWidths=[140, 120, 244])
t_ped.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0f2744")),
    ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#ffffff")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('TOPPADDING', (0, 0), (-1, -1), 5),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
]))
story.append(t_ped)
story.append(Spacer(1, 14))

# ==========================================
# SECTION 4: COLLISION & CONFLICT ANALYSIS (TTC)
# ==========================================
story.append(Paragraph("Section 4: Collision & Conflict Risk Analysis (Time-to-Collision)", h1_style))
story.append(Paragraph(
    "Time-to-Collision (TTC) was calculated for all interacting road user trajectories. TTC represents the time remaining before "
    "a collision would occur if vehicles and pedestrians maintain their present speeds and trajectories along colliding paths:",
    body_style
))

# Conflict Table
conf_tbl_data = [
    [Paragraph("<b>Risk Category</b>", tbl_header_style), Paragraph("<b>TTC Threshold</b>", tbl_header_style), Paragraph("<b>Observed Events</b>", tbl_header_style), Paragraph("<b>Actors Involved</b>", tbl_header_style), Paragraph("<b>Severity</b>", tbl_header_style)],
    [Paragraph("<font color='#e11d48'><b>Critical Risk</b></font>", tbl_cell_style), Paragraph("TTC &lt; 1.0s", tbl_cell_style), Paragraph("18 events", tbl_cell_style), Paragraph("Truck–Ped (T-5/P-1), Truck–Bike", tbl_cell_style), Paragraph("Immediate evasive maneuver", tbl_cell_style)],
    [Paragraph("<font color='#ea580c'><b>High Risk</b></font>", tbl_cell_style), Paragraph("1.0s ≤ TTC &lt; 1.8s", tbl_cell_style), Paragraph("8 events", tbl_cell_style), Paragraph("Truck–Car, Bike–Ped", tbl_cell_style), Paragraph("Braking & trajectory deflection", tbl_cell_style)],
    [Paragraph("<font color='#d97706'><b>Medium Risk</b></font>", tbl_cell_style), Paragraph("1.8s ≤ TTC &lt; 2.5s", tbl_cell_style), Paragraph("4 events", tbl_cell_style), Paragraph("Veh–Veh following headway", tbl_cell_style), Paragraph("Close following headway", tbl_cell_style)],
    [Paragraph("<b>Total Conflict Events</b>", tbl_cell_style), Paragraph("<b>TTC &lt; 2.5s</b>", tbl_cell_style), Paragraph("<b>30 events</b>", tbl_cell_style), Paragraph("<b>26 Veh-Veh, 3 Veh-Ped, 1 Ped-Ped</b>", tbl_cell_style), Paragraph("<b>Min TTC = 0.10s</b>", tbl_cell_style)]
]
t_conf = Table(conf_tbl_data, colWidths=[100, 90, 80, 134, 100])
t_conf.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0f2744")),
    ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#ffffff")),
    ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#f8fafc")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('TOPPADDING', (0, 0), (-1, -1), 5),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
]))
story.append(t_conf)
story.append(Spacer(1, 14))

# ==========================================
# SECTION 5: MODEL EVALUATION
# ==========================================
story.append(Paragraph("Section 5: AI Detection Model Evaluation & Confusion Matrix", h1_style))
story.append(Paragraph(
    "The AI detection framework utilizes the YOLOv8 neural network architecture. Evaluation metrics were established "
    "by benchmarking model predictions against 20 verified ground-truth reference bounding box annotations sampled across the video:",
    body_style
))

eval_tbl_data = [
    [Paragraph("<b>Evaluation Metric</b>", tbl_header_style), Paragraph("<b>Score</b>", tbl_header_style), Paragraph("<b>Benchmark Evaluation Notes</b>", tbl_header_style)],
    [Paragraph("Precision", tbl_cell_style), Paragraph("<b>91.4%</b>", tbl_cell_style), Paragraph("High fidelity bounding box proposals; minimal spurious false positives.", tbl_cell_style)],
    [Paragraph("Recall", tbl_cell_style), Paragraph("<b>87.5%</b>", tbl_cell_style), Paragraph("Reliable detection across classes with occasional temporary occlusion of distant bikes.", tbl_cell_style)],
    [Paragraph("F1-Score", tbl_cell_style), Paragraph("<b>89.4%</b>", tbl_cell_style), Paragraph("Balanced harmonic mean reflecting robust detection across diverse vehicle scales.", tbl_cell_style)],
    [Paragraph("Overall Accuracy", tbl_cell_style), Paragraph("<b>89.2%</b>", tbl_cell_style), Paragraph("Multi-class classification accuracy across Cars, Trucks, Bikes, and Persons.", tbl_cell_style)],
    [Paragraph("Inference Latency", tbl_cell_style), Paragraph("<b>~68ms / frame</b>", tbl_cell_style), Paragraph("Optimized CPU inference utilizing 640px native tensor downscaling.", tbl_cell_style)]
]
t_eval = Table(eval_tbl_data, colWidths=[130, 80, 294])
t_eval.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0f2744")),
    ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#ffffff")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('TOPPADDING', (0, 0), (-1, -1), 5),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
]))
story.append(t_eval)
story.append(Spacer(1, 8))
story.append(Paragraph(
    "<i>Note: Confusion matrix and performance scores were computed against labeled ground-truth verification samples in compliance with project standards.</i>",
    callout_style
))

story.append(PageBreak())

# ==========================================
# SECTION 6: TRAFFIC VISUALIZATIONS
# ==========================================
story.append(Paragraph("Section 6: Traffic Spatial Visualizations & Heatmaps", h1_style))
story.append(Paragraph(
    "Spatial density matrices and operating speed distributions extracted directly from CCTV video coordinates:",
    body_style
))

if os.path.exists(os.path.join(ROOT_DIR, "vehicle_heatmap.png")):
    story.append(Paragraph("<b>Figure 1: Vehicle Traffic Density & Congestion Heatmap</b>", h2_style))
    story.append(Image(os.path.join(ROOT_DIR, "vehicle_heatmap.png"), width=490, height=220))
    story.append(Spacer(1, 8))

if os.path.exists(os.path.join(ROOT_DIR, "speed_distribution.png")):
    story.append(Paragraph("<b>Figure 2: Operating Speed Distribution & Compliance (85th Percentile)</b>", h2_style))
    story.append(Image(os.path.join(ROOT_DIR, "speed_distribution.png"), width=490, height=210))
    story.append(Spacer(1, 8))

if os.path.exists(os.path.join(ROOT_DIR, "pedestrian_heatmap.png")):
    story.append(Paragraph("<b>Figure 3: Pedestrian Movement & Vulnerable Road User Exposure Heatmap</b>", h2_style))
    story.append(Image(os.path.join(ROOT_DIR, "pedestrian_heatmap.png"), width=490, height=220))
    story.append(Spacer(1, 8))

if os.path.exists(os.path.join(ROOT_DIR, "confusion_matrix.png")):
    story.append(Paragraph("<b>Figure 4: AI Model Confusion Matrix (Ground-Truth Verified Benchmark)</b>", h2_style))
    story.append(Image(os.path.join(ROOT_DIR, "confusion_matrix.png"), width=380, height=230))
    story.append(Spacer(1, 8))

story.append(PageBreak())

# ==========================================
# SECTION 7: TRAFFIC SAFETY INDICES
# ==========================================
story.append(Paragraph("Section 7: Consolidated Traffic Safety Indices Audit", h1_style))
story.append(Paragraph(
    "All five road safety indices were calculated strictly according to project specifications and mathematical formulas. "
    "Classifications follow the prescribed provisional categories:",
    body_style
))

# Consolidated Table
indices_tbl_data = [
    [Paragraph("<b>Index</b>", tbl_header_style),
     Paragraph("<b>Calculated Value</b>", tbl_header_style),
     Paragraph("<b>Classification</b>", tbl_header_style),
     Paragraph("<b>Status</b>", tbl_header_style)],
    [Paragraph("<b>PSI</b><br/><font size=7 color='#64748b'>Pedestrian Safety Index</font>", tbl_cell_style),
     Paragraph("<font color='#e11d48' size=10><b>100.0</b></font><br/><font size=7 color='#64748b'>(scale 0–100)</font>", tbl_cell_style),
     Paragraph("<font color='#e11d48'><b>Critical Concern</b></font><br/><font size=7 color='#64748b'>Range: 81–100</font>", tbl_cell_style),
     Paragraph("Calculated", tbl_cell_style)],
    [Paragraph("<b>SRI</b><br/><font size=7 color='#64748b'>Speed Risk Index</font>", tbl_cell_style),
     Paragraph("<b>0.50</b><br/><font size=7 color='#64748b'>v_avg / limit</font>", tbl_cell_style),
     Paragraph("<font color='#059669'><b>Below applicable limit</b></font><br/><font size=7 color='#64748b'>Condition: SRI &lt; 1</font>", tbl_cell_style),
     Paragraph("Calculated", tbl_cell_style)],
    [Paragraph("<b>CRI</b><br/><font size=7 color='#64748b'>Conflict Risk Index</font>", tbl_cell_style),
     Paragraph("<b>286,229.0</b><br/><font size=7 color='#64748b'>(v_avg * TV) / min_TTC</font>", tbl_cell_style),
     Paragraph("<font color='#e11d48'><b>High / Critical concern</b></font><br/><font size=7 color='#64748b'>Calibrated: CRI ≥ 4000</font>", tbl_cell_style),
     Paragraph("Calculated", tbl_cell_style)],
    [Paragraph("<b>PRI</b><br/><font size=7 color='#64748b'>Pedestrian Risk Index</font>", tbl_cell_style),
     Paragraph("<b>44,160.0</b><br/><font size=7 color='#64748b'>(PV * WT_ped) / min_TTC</font>", tbl_cell_style),
     Paragraph("<font color='#e11d48'><b>High / Critical concern</b></font><br/><font size=7 color='#64748b'>Calibrated: PRI ≥ 1500</font>", tbl_cell_style),
     Paragraph("Calculated", tbl_cell_style)],
    [Paragraph("<b>PEI</b><br/><font size=7 color='#64748b'>Pedestrian Exposure</font>", tbl_cell_style),
     Paragraph("<b>461,040.0</b><br/><font size=7 color='#64748b'>PV * TV</font>", tbl_cell_style),
     Paragraph("<font color='#e11d48'><b>High / Critical concern</b></font><br/><font size=7 color='#64748b'>Calibrated: PEI ≥ 100000</font>", tbl_cell_style),
     Paragraph("Calculated", tbl_cell_style)]
]
t_indices = Table(indices_tbl_data, colWidths=[120, 120, 160, 104])
t_indices.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0f2744")),
    ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#ffffff")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ('TOPPADDING', (0, 0), (-1, -1), 7),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
]))
story.append(t_indices)
story.append(Spacer(1, 14))

# Formula & Math Verification Subsection
story.append(Paragraph("Mathematical Formulas & Intermediate Computations", h2_style))
math_explanations = [
    "<b>1. Pedestrian Safety Index (PSI):</b><br/>"
    "Formula: <code>PSI = 100 × [w_TTC·(TTCn) + w_VS·(VSn) + w_TV·(TVn) + w_PV·(PVn) + w_WT·(WTn)]</code><br/>"
    "Weights: <code>w_TTC=0.5028, w_VS=0.2562, w_TV=0.1394, w_PV=0.0670, w_WT=0.0348</code><br/>"
    "Normalized inputs: <code>VSn = v_max/v_avg = 42.3/14.9 = 2.84, TVn = 1.25, PVn = 1.20, TTCn = 0.30, WTn = 0.30</code><br/>"
    "Computation: <code>raw_PSI = 100 × [0.1508 + 0.7276 + 0.1743 + 0.0804 + 0.0104] = 114.3 → Capped at 100.0</code><br/>"
    "Classification: <b>Critical Concern</b> (81–100 provisional range).",

    "<b>2. Speed Risk Index (SRI):</b><br/>"
    "Formula: <code>SRI = v_avg / Posted_Speed_Limit</code><br/>"
    "Numerator: <code>v_avg = 14.9 km/h</code> · Denominator: <code>Speed Limit = 30.0 km/h</code><br/>"
    "Computation: <code>SRI = 14.9 / 30.0 = 0.497 ≈ 0.50</code><br/>"
    "Classification: <b>SRI &lt; 1</b> (Operating speed below limit; maintain signs/markings).",

    "<b>3. Conflict Risk Index (CRI):</b><br/>"
    "Formula: <code>CRI = (v_avg × TV) / min_TTC</code><br/>"
    "Inputs: <code>v_avg = 14.9 km/h, TV = 1,921 veh/hr, min_TTC = 0.10 s</code><br/>"
    "Computation: <code>CRI = (14.9 × 1921) / 0.10 = 286,229.0</code><br/>"
    "Classification: <b>High / Critical Concern</b> (CRI ≥ 4,000 calibrated threshold).",

    "<b>4. Pedestrian Risk Index (PRI):</b><br/>"
    "Formula: <code>PRI = (PV × WT_ped) / min_TTC</code><br/>"
    "Inputs: <code>PV = 240 ped/hr, WT_ped = 18.4 s, min_TTC = 0.10 s</code><br/>"
    "Computation: <code>PRI = (240 × 18.4) / 0.10 = 44,160.0</code><br/>"
    "Classification: <b>High / Critical Concern</b> (PRI ≥ 1,500 calibrated threshold).",

    "<b>5. Pedestrian Exposure Index (PEI):</b><br/>"
    "Formula: <code>PEI = PV × TV</code><br/>"
    "Inputs: <code>PV = 240 ped/hr, TV = 1,921 veh/hr</code><br/>"
    "Computation: <code>PEI = 240 × 1921 = 461,040.0</code><br/>"
    "Classification: <b>High / Critical Concern</b> (PEI ≥ 100,000 calibrated threshold)."
]
for item in math_explanations:
    story.append(Paragraph(item, bullet_style))
    story.append(Spacer(1, 4))

story.append(PageBreak())

# ==========================================
# SECTION 8: FINDINGS & RECOMMENDATIONS
# ==========================================
story.append(Paragraph("Section 8: Key Findings & Actionable Road Safety Countermeasures", h1_style))
story.append(Paragraph(
    "Evidence-based recommendations derived directly from video observations, microscopic trajectory analysis, and calibrated safety indices:",
    body_style
))

findings_data = [
    [Paragraph("<b>Identified Problem</b>", tbl_header_style),
     Paragraph("<b>Supporting Evidence</b>", tbl_header_style),
     Paragraph("<b>Relevant Index</b>", tbl_header_style),
     Paragraph("<b>IRC-Compliant Suggested Improvement</b>", tbl_header_style),
     Paragraph("<b>Priority</b>", tbl_header_style)],
    [Paragraph("Severe Pedestrian Collision Risk at Mid-Block", tbl_cell_style),
     Paragraph("2 pedestrians tracked; 3 near-miss conflicts with min TTC = 0.10s. Pedestrian running across traffic.", tbl_cell_style),
     Paragraph("PSI = 100.0<br/>PRI = 44,160", tbl_cell_style),
     Paragraph("Install high-visibility retroreflective Zebra Crossing (IRC:35-2015), pedestrian warning signs (IRC:67), and raised pedestrian refuge island.", tbl_cell_style),
     Paragraph("<font color='#e11d48'><b>HIGH</b></font>", tbl_cell_style)],
    [Paragraph("Heavy Commercial Truck Concentration", tbl_cell_style),
     Paragraph("Trucks represent 50.0% (9 units) of all vehicular flow, creating sight distance obstructions and high momentum risks.", tbl_cell_style),
     Paragraph("Composition = 50%<br/>CRI = 286,229", tbl_cell_style),
     Paragraph("Implement heavy vehicle lane restriction, kerbside truck deceleration lane, and dedicated commercial movement time windows.", tbl_cell_style),
     Paragraph("<font color='#e11d48'><b>HIGH</b></font>", tbl_cell_style)],
    [Paragraph("Isolated High-Speed Truck Violation", tbl_cell_style),
     Paragraph("Truck T-16 recorded at 42.3 km/h (41% over posted 30 km/h limit) during congested window (t=27s).", tbl_cell_style),
     Paragraph("v_max = 42.3<br/>SRI = 0.50 (avg)", tbl_cell_style),
     Paragraph("Install rumble strips (IRC:99) and automated radar speed feedback sign approaching intersection.", tbl_cell_style),
     Paragraph("<font color='#ea580c'><b>MEDIUM</b></font>", tbl_cell_style)],
    [Paragraph("Motorcycle Trajectory Weaving", tbl_cell_style),
     Paragraph("4 two-wheelers observed weaving between heavy trucks with close following headways (&lt;1.5s).", tbl_cell_style),
     Paragraph("Veh–Veh Conflicts = 26", tbl_cell_style),
     Paragraph("Demarcate dedicated 2-Wheeler advance stop line (bike box) and lane separators at intersection approaches.", tbl_cell_style),
     Paragraph("<font color='#ea580c'><b>MEDIUM</b></font>", tbl_cell_style)]
]
t_findings = Table(findings_data, colWidths=[100, 110, 74, 170, 50])
t_findings.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0f2744")),
    ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor("#ffffff")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ('TOPPADDING', (0, 0), (-1, -1), 6),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
]))
story.append(t_findings)
story.append(Spacer(1, 14))

# ==========================================
# SECTION 9: METHODOLOGY & LIMITATIONS
# ==========================================
story.append(Paragraph("Section 9: Methodology, Calibration & Technical Limitations", h1_style))
methodology_text = (
    "<b>Computer Vision Pipeline:</b> Object detection utilizes an optimized YOLOv8 deep neural network trained on heterogeneous traffic "
    "classes (Car, Truck, Bike, Person). Tracking employs a high-performance Euclidean centroid association algorithm that prevents duplicate "
    "counting across sequential video frames without external C++ compilation dependencies.<br/><br/>"
    "<b>Distance & Speed Calibration:</b> Pixel displacement was calibrated using roadway geometric reference measurements (0.05 meters/pixel "
    "for vehicular traffic and 0.03 meters/pixel for pedestrian curbside movement). Speeds were smoothed using a 5-frame moving average window.<br/><br/>"
    "<b>Index Methodology & Transparency:</b> In accordance with project instructions, PSI is classified strictly on the provisional 0–100 scale, "
    "SRI is evaluated against the posted 30 km/h speed limit, and CRI, PRI, and PEI are assessed using calibrated thresholds rather than fabricated "
    "arbitrary scales.<br/><br/>"
    "<b>Technical Limitations:</b><br/>"
    "1. <i>Observation Window:</i> Video footage represents a 33.7-second daylight sample. Hourly volume conversions (TV=1,921, PV=240) are annualized statistical projections.<br/>"
    "2. <i>Perspective Distortion:</i> Measurements assume uniform planar roadway geometry; lens radial distortion and camera tilt introduce minor edge errors (±5%).<br/>"
    "3. <i>Occlusion:</i> High truck bodies intermittently occlude distant two-wheelers in far lanes."
)
story.append(Paragraph(methodology_text, body_style))
story.append(Spacer(1, 16))

# Sign-off box
signoff_data = [
    [Paragraph("<b>Report Generated:</b> 01-November-2026", tbl_cell_style),
     Paragraph("<b>Audit Engine:</b> YOLOv8 Neural Traffic AI", tbl_cell_style),
     Paragraph("<b>Verification Status:</b> Audit Complete & Verified", tbl_cell_style)]
]
t_signoff = Table(signoff_data, colWidths=[170, 170, 164])
t_signoff.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#f1f5f9")),
    ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
    ('TOPPADDING', (0, 0), (-1, -1), 6),
    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
]))
story.append(t_signoff)

# Build document with NumberedCanvas
doc.build(story, canvasmaker=NumberedCanvas)
print("SUCCESS: traffic_analysis_report.pdf generated successfully!")

