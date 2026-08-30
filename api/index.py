from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import os
import json
import logging
import time
import threading
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="St. Francis Clubs API v3.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic models
class JoinClubRequest(BaseModel):
    user_email: str
    first_name: str
    last_name: str
    club_name: str

# Google Sheets configuration
CLUBS_SHEET_ID = os.getenv('GOOGLE_SHEET_ID')  # Main clubs directory sheet
JOIN_SHEET_ID = os.getenv('JOIN_SHEET_ID', '1R_nv0Q0EDzkEtZ2YnnYfmhxiVkTbQjSgVcbiIHbVUoM')  # Join registrations sheet

# Serve the club list from memory for 2 minutes so a traffic spike does not
# call Google Sheets once per student page load.
CLUBS_CACHE_TTL_SECONDS = 120
_clubs_cache = {"data": None, "expires_at": 0.0}
_clubs_lock = threading.Lock()

def clean_json_string(json_str):
    """Clean and parse JSON string with multiple fallback methods"""
    if not json_str:
        return None
    
    # Remove outer quotes if present
    json_str = json_str.strip()
    if json_str.startswith('"') and json_str.endswith('"'):
        json_str = json_str[1:-1]
    if json_str.startswith("'") and json_str.endswith("'"):
        json_str = json_str[1:-1]
    
    # Replace escaped quotes
    json_str = json_str.replace('\\"', '"')
    json_str = json_str.replace("\\'", "'")
    
    # Try to parse
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error: {e}")
        logger.error(f"JSON string: {json_str[:200]}...")
        return None

def add_student_to_club_sheet(club_name: str, first_name: str, last_name: str, user_email: str):
    """Add student registration to the specific club's tab in Google Sheets"""
    try:
        # Get environment variables
        credentials_json = os.getenv('GOOGLE_CREDENTIALS_JSON')
        
        if not credentials_json:
            logger.error("Google credentials not configured")
            return False
        
        # Parse credentials
        credentials_info = clean_json_string(credentials_json)
        if not credentials_info:
            logger.error("Failed to parse Google credentials")
            return False
        
        # Create credentials with write permissions
        credentials = service_account.Credentials.from_service_account_info(
            credentials_info, 
            scopes=['https://www.googleapis.com/auth/spreadsheets']
        )
        
        # Build service
        service = build('sheets', 'v4', credentials=credentials)
        
        # Create the sheet name based on club name
        # Convert club name to match the tab names (handle spaces, special chars)
        sheet_name = club_name.replace(" ", " ")  # Keep spaces as is for now
        
        # Try different variations of the sheet name
        possible_names = [
            club_name,                           # Exact match
            f"'{club_name}'",                   # Quoted name
            club_name.strip(),                  # Remove whitespace
            club_name.replace(" ", ""),         # Remove spaces
            club_name.replace(" ", "_"),        # Replace spaces with underscores
            club_name.title(),                  # Title case
            club_name.upper(),                  # Upper case
            club_name.lower(),                  # Lower case
            club_name.replace("THE ", ""),      # Remove "THE " prefix
            club_name.replace("The ", ""),      # Remove "The " prefix
        ]
        
        logger.info(f"Attempting to write to sheet for club: '{club_name}'. Will try variations: {possible_names}")
        
        # Find the next empty row and append the data
        values = [[first_name, last_name, user_email]]
        
        success = False
        for name_variant in possible_names:
            try:
                # Try to append to this sheet name
                range_name = f"{name_variant}!A:C"
                
                body = {
                    'values': values
                }
                
                result = service.spreadsheets().values().append(
                    spreadsheetId=JOIN_SHEET_ID,
                    range=range_name,
                    valueInputOption='RAW',
                    body=body
                ).execute()
                
                logger.info(f"Successfully added {first_name} {last_name} to {name_variant} sheet")
                success = True
                break
                
            except Exception as e:
                logger.warning(f"Failed to write to sheet '{name_variant}': {e}")
                continue
        
        if not success:
            # If all variations failed, log the issue but don't try to create a new sheet
            logger.error(f"Could not find any matching sheet for club '{club_name}'. Available variations tried: {possible_names}")
            
            # Try one more time with just the exact club name in quotes
            try:
                range_name = f"'{club_name}'!A:C"
                body = {'values': values}
                
                result = service.spreadsheets().values().append(
                    spreadsheetId=JOIN_SHEET_ID,
                    range=range_name,
                    valueInputOption='RAW',
                    body=body
                ).execute()
                
                logger.info(f"Successfully added {first_name} {last_name} to '{club_name}' sheet using quoted name")
                success = True
                
            except Exception as e:
                logger.error(f"Final attempt failed for '{club_name}': {e}")
                # Don't try to create new sheets anymore
        
        return success
        
    except Exception as e:
        logger.error(f"Failed to add student to sheet: {e}")
        return False

def fetch_clubs_from_sheet():
    """Read the club directory from Google Sheets (uncached)."""
    credentials_json = os.getenv('GOOGLE_CREDENTIALS_JSON')
    sheet_id = os.getenv('GOOGLE_SHEET_ID')
    
    logger.info(f"Sheet ID: {sheet_id}")
    logger.info(f"Credentials present: {bool(credentials_json)}")
    
    if not credentials_json:
        raise HTTPException(status_code=500, detail="GOOGLE_CREDENTIALS_JSON not found")
    if not sheet_id:
        raise HTTPException(status_code=500, detail="GOOGLE_SHEET_ID not found")
    
    credentials_info = clean_json_string(credentials_json)
    if not credentials_info:
        raise HTTPException(status_code=500, detail="Failed to parse Google credentials JSON")
    
    logger.info(f"Credentials parsed successfully. Project: {credentials_info.get('project_id', 'unknown')}")
    
    credentials = service_account.Credentials.from_service_account_info(
        credentials_info, 
        scopes=['https://www.googleapis.com/auth/spreadsheets.readonly']
    )
    
    service = build('sheets', 'v4', credentials=credentials)
    logger.info("Google Sheets service created successfully")
    
    result = service.spreadsheets().values().get(
        spreadsheetId=sheet_id,
        range='A1:D1000'
    ).execute()
    
    values = result.get('values', [])
    logger.info(f"Retrieved {len(values)} rows from sheet")
    
    if not values:
        return []
    
    clubs = []
    for i, row in enumerate(values):
        logger.info(f"Processing row {i}: {row}")
        
        if i == 0:
            continue
            
        while len(row) < 4:
            row.append("")
        
        if row[0] and row[0].strip():
            club = {
                "name": row[0].strip(),
                "description": row[1].strip() if row[1] else "No description available",
                "form_link": row[2].strip() if row[2] else "#",
                "leader_email": row[3].strip() if row[3] else ""
            }
            clubs.append(club)
            logger.info(f"Added club: {club['name']}")
    
    logger.info(f"Returning {len(clubs)} clubs")
    return clubs

def load_clubs():
    """Return clubs from memory when possible; refresh from Sheets every 2 minutes."""
    now = time.time()
    cached = _clubs_cache["data"]
    if cached is not None and now < _clubs_cache["expires_at"]:
        logger.info("Returning cached club list")
        return cached
    
    with _clubs_lock:
        now = time.time()
        cached = _clubs_cache["data"]
        if cached is not None and now < _clubs_cache["expires_at"]:
            logger.info("Returning cached club list")
            return cached
        try:
            clubs = fetch_clubs_from_sheet()
            _clubs_cache["data"] = clubs
            _clubs_cache["expires_at"] = time.time() + CLUBS_CACHE_TTL_SECONDS
            return clubs
        except Exception as e:
            if _clubs_cache["data"] is not None:
                logger.warning(f"Sheets fetch failed; serving stale club list: {e}")
                return _clubs_cache["data"]
            raise

@app.get("/clubs")
async def get_clubs():
    """Get all clubs from Google Sheet with comprehensive error handling"""
    try:
        clubs = load_clubs()
        return JSONResponse(
            content=clubs,
            headers={
                "Cache-Control": "public, max-age=60, s-maxage=120, stale-while-revalidate=600"
            },
        )
    except HttpError as e:
        logger.error(f"Google Sheets API error: {e}")
        raise HTTPException(status_code=500, detail=f"Google Sheets API error: {str(e)}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

@app.post("/join-club")
async def join_club(request: JoinClubRequest):
    """Handle club join requests and send notifications to club leaders"""
    try:
        # First, get all clubs to find the club leader email
        clubs = load_clubs()
        
        # Find the specific club
        target_club = None
        for club in clubs:
            if club['name'].lower() == request.club_name.lower():
                target_club = club
                break
        
        if not target_club:
            raise HTTPException(status_code=404, detail="Club not found")
        
        if not target_club.get('leader_email'):
            raise HTTPException(status_code=400, detail="Club leader email not configured")
        
        # Add student to the club's Google Sheet tab
        success = add_student_to_club_sheet(
            target_club['name'], 
            request.first_name,
            request.last_name,
            request.user_email
        )
        
        if success:
            return {
                "success": True, 
                "message": f"Successfully joined {target_club['name']}! Your information has been recorded."
            }
        else:
            raise HTTPException(status_code=500, detail="Failed to record your registration")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in join_club: {e}")
        raise HTTPException(status_code=500, detail=f"Error processing request: {str(e)}")

@app.get("/debug")
async def debug_info():
    """Debug endpoint to check configuration"""
    credentials_json = os.getenv('GOOGLE_CREDENTIALS_JSON')
    sheet_id = os.getenv('GOOGLE_SHEET_ID')
    
    return {
        "status": "debug",
        "has_credentials": bool(credentials_json),
        "credentials_length": len(credentials_json) if credentials_json else 0,
        "credentials_preview": credentials_json[:100] + "..." if credentials_json else None,
        "has_sheet_id": bool(sheet_id),
        "sheet_id": sheet_id,
        "sheet_id_length": len(sheet_id) if sheet_id else 0
    }

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse(content="""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>St. Francis High School Clubs</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: 'Times New Roman', Times, serif;
            background: linear-gradient(135deg, #5D4037 0%, #6D4C41 50%, #8D6E63 100%);
            min-height: 100vh;
            padding: 15px;
            line-height: 1.6;
            color: #3E2723;
        }
        
        .container {
            max-width: 1200px;
            margin: 0 auto;
            background: rgba(255, 255, 255, 0.98);
            border-radius: 24px;
            box-shadow: 0 25px 50px rgba(0, 0, 0, 0.15);
            overflow: hidden;
            backdrop-filter: blur(10px);
        }
        
        .header {
            background: linear-gradient(135deg, #3E2723 0%, #5D4037 50%, #6D4C41 100%);
            color: #D7CCC8;
            padding: 50px 40px;
            text-align: center;
            position: relative;
            overflow: hidden;
            border-bottom: 4px solid #8D6E63;
        }
        
        .header::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: url('data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><pattern id="grain" width="100" height="100" patternUnits="userSpaceOnUse"><circle cx="20" cy="20" r="1" fill="rgba(255,255,255,0.05)"/><circle cx="80" cy="40" r="1" fill="rgba(255,255,255,0.05)"/><circle cx="40" cy="80" r="1" fill="rgba(255,255,255,0.05)"/></pattern></defs><rect width="100" height="100" fill="url(%23grain)"/></svg>');
            opacity: 0.3;
        }
        
        .header-content {
            position: relative;
            z-index: 1;
        }
        
        .header h1 {
            font-size: 2.8rem;
            font-weight: 400;
            margin-bottom: 15px;
            text-shadow: 2px 2px 4px rgba(0, 0, 0, 0.4);
            letter-spacing: 1px;
            font-family: 'Times New Roman', serif;
            color: #F5F5DC;
        }
        
        .header p {
            font-size: 1.1rem;
            opacity: 0.9;
            font-weight: 300;
            max-width: 600px;
            margin: 0 auto;
            font-style: italic;
            color: #D7CCC8;
        }
        
        .content {
            padding: 50px 40px;
        }
        
        .email-section {
            background: linear-gradient(135deg, #F5F5DC, #EFEBE9);
            border: 2px solid #8D6E63;
            padding: 30px;
            border-radius: 15px;
            margin-bottom: 40px;
            box-shadow: 0 6px 12px rgba(62, 39, 35, 0.15);
        }
        
        .email-section h3 {
            color: #3E2723;
            margin-bottom: 15px;
            font-size: 1.3rem;
            font-weight: 600;
            font-family: 'Times New Roman', serif;
        }
        
        .student-form {
            display: grid;
            gap: 15px;
            grid-template-columns: 1fr 1fr 2fr;
            align-items: center;
        }
        
        .form-input {
            padding: 12px 16px;
            border: 2px solid #D7CCC8;
            border-radius: 8px;
            font-size: 1rem;
            font-family: 'Times New Roman', serif;
            background: white;
            transition: border-color 0.3s ease;
        }
        
        @media (max-width: 768px) {
            .student-form {
                grid-template-columns: 1fr;
            }
        }
        
        .form-input:focus {
            outline: none;
            border-color: #8D6E63;
            box-shadow: 0 0 0 3px rgba(141, 110, 99, 0.1);
        }
        
        .email-status {
            padding: 8px 12px;
            border-radius: 6px;
            font-size: 0.9rem;
            font-weight: 500;
            display: none;
        }
        
        .email-status.success {
            background: #d4edda;
            color: #155724;
            border: 1px solid #c3e6cb;
            display: block;
        }
        
        .email-status.error {
            background: #f8d7da;
            color: #721c24;
            border: 1px solid #f5c6cb;
            display: block;
        }
        
        .loading {
            text-align: center;
            padding: 80px 20px;
            color: #666;
            font-size: 1.2rem;
        }
        
        .loading::after {
            content: '';
            display: inline-block;
            width: 20px;
            height: 20px;
            border: 3px solid #5D4037;
            border-radius: 50%;
            border-top-color: transparent;
            animation: spin 1s ease-in-out infinite;
            margin-left: 10px;
        }
        
        @keyframes spin {
            to { transform: rotate(360deg); }
        }
        
        .error {
            background: linear-gradient(135deg, #fee2e2, #fecaca);
            border: 2px solid #f87171;
            color: #dc2626;
            padding: 25px;
            border-radius: 16px;
            text-align: center;
            margin: 30px 0;
            font-weight: 500;
            box-shadow: 0 4px 6px rgba(220, 38, 38, 0.1);
        }
        
        .stats {
            background: linear-gradient(135deg, #F5F5DC, #EFEBE9);
            border: 2px solid #8D6E63;
            padding: 30px;
            border-radius: 15px;
            text-align: center;
            margin-bottom: 40px;
            box-shadow: 0 6px 12px rgba(62, 39, 35, 0.15);
        }
        
        .stats h3 {
            color: #3E2723;
            margin-bottom: 12px;
            font-size: 1.1rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 1px;
            font-family: 'Times New Roman', serif;
        }
        
        .club-count {
            font-size: 3.5rem;
            font-weight: 700;
            color: #5D4037;
            margin-bottom: 8px;
            text-shadow: 1px 1px 2px rgba(0, 0, 0, 0.1);
        }
        
        .stats p {
            color: #6D4C41;
            font-weight: 400;
            font-style: italic;
        }
        
        .clubs-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
            gap: 30px;
            margin-top: 40px;
        }
        
        .club-card {
            background: linear-gradient(135deg, #FAFAFA, #F5F5DC);
            border: 2px solid #D7CCC8;
            border-radius: 12px;
            padding: 35px;
            transition: all 0.3s ease;
            position: relative;
            overflow: hidden;
            box-shadow: 0 6px 12px rgba(62, 39, 35, 0.1);
        }
        
        .club-card::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 6px;
            background: linear-gradient(135deg, #3E2723, #5D4037, #8D6E63);
        }
        
        .club-card:hover {
            border-color: #8D6E63;
            box-shadow: 0 8px 16px rgba(62, 39, 35, 0.15);
        }
        
        .club-name {
            font-size: 1.4rem;
            font-weight: 600;
            color: #3E2723;
            margin-bottom: 15px;
            line-height: 1.3;
            font-family: 'Times New Roman', serif;
            letter-spacing: 0.5px;
        }
        
        .club-description {
            color: #5D4037;
            line-height: 1.6;
            margin-bottom: 25px;
            font-size: 0.95rem;
            font-weight: 400;
        }
        
        .join-button {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            background: linear-gradient(135deg, #3E2723, #5D4037, #6D4C41);
            color: #F5F5DC;
            padding: 12px 24px;
            text-decoration: none;
            border-radius: 8px;
            font-weight: 600;
            font-size: 0.95rem;
            transition: all 0.3s ease;
            box-shadow: 0 4px 8px rgba(62, 39, 35, 0.3);
            position: relative;
            overflow: hidden;
            border: 1px solid #8D6E63;
            font-family: 'Times New Roman', serif;
            letter-spacing: 0.5px;
        }
        
        .join-button::before {
            content: '';
            position: absolute;
            top: 0;
            left: -100%;
            width: 100%;
            height: 100%;
            background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.2), transparent);
            transition: left 0.5s;
        }
        
        .join-button:hover::before {
            left: 100%;
        }
        
        .join-button:hover {
            background: linear-gradient(135deg, #5D4037, #6D4C41, #8D6E63);
            border-color: #A1887F;
            box-shadow: 0 4px 10px rgba(62, 39, 35, 0.35);
        }
        
        .join-button:active {
            transform: translateY(1px);
            box-shadow: 0 2px 5px rgba(62, 39, 35, 0.4);
        }
        
        .join-button:disabled {
            background: linear-gradient(135deg, #4CAF50, #45a049);
            cursor: not-allowed;
            transform: none;
        }
        
        .join-button.joined {
            background: linear-gradient(135deg, #4CAF50, #45a049);
            cursor: not-allowed;
            transform: none;
        }
        
        .join-button.joining {
            background: linear-gradient(135deg, #6D4C41, #8D6E63);
            opacity: 0.7;
            cursor: wait;
            transform: none;
        }
        
        .join-button svg {
            width: 18px;
            height: 18px;
        }
        
        @media (max-width: 768px) {
            body { padding: 10px; }
            .header { padding: 40px 25px; }
            .header h1 { font-size: 2.2rem; }
            .content { padding: 40px 25px; }
            .clubs-grid { 
                grid-template-columns: 1fr; 
                gap: 25px; 
            }
            .club-card { padding: 25px; }
            .join-button { padding: 12px 24px; }
        }
        
        @media (max-width: 480px) {
            .header h1 { font-size: 1.8rem; }
            .header p { font-size: 1rem; }
            .club-count { font-size: 2.5rem; }
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div class="header-content">
                            <h1>St. Francis High School Golden Knights</h1>
            <p>Student Organizations & Clubs Directory</p>
            </div>
        </div>
        
        <div class="content">
            <div class="email-section">
                <h3>Join Clubs Instantly</h3>
                <div class="student-form">
                    <input type="text" id="firstName" class="form-input" placeholder="First Name" required>
                    <input type="text" id="lastName" class="form-input" placeholder="Last Name" required>
                    <input type="email" id="userEmail" class="form-input" placeholder="Enter your email address" required>
                </div>
                <div id="emailStatus" class="email-status" style="margin-top: 15px;"></div>
                <p style="margin-top: 15px; color: #6D4C41; font-size: 0.9rem; font-style: italic;">
                    Enter your information above, then click "Join Now" on any club to instantly notify the club leader!
                </p>
            </div>
            
            <div id="loading" class="loading">
                Loading clubs
            </div>
            
            <div id="error" class="error" style="display: none;">
                <strong>Oops!</strong> Unable to load clubs right now. Please try again in a moment.
            </div>
            
            <div id="stats" class="stats" style="display: none;">
                <h3>Active Organizations</h3>
                <div class="club-count" id="club-count">0</div>
                <p>student clubs ready for you to join</p>
            </div>
            
            <div id="clubs-container" class="clubs-grid"></div>
        </div>
    </div>

    <script>
        async function loadClubs() {
            try {
                console.log('Fetching clubs...');
                const response = await fetch('/clubs');
                
                if (!response.ok) {
                    const errorData = await response.json();
                    throw new Error(errorData.detail || 'Failed to fetch clubs');
                }
                
                const clubs = await response.json();
                console.log('Clubs loaded:', clubs);
                
                document.getElementById('loading').style.display = 'none';
                
                if (clubs.length === 0) {
                    document.getElementById('error').innerHTML = '<strong>No clubs found!</strong> Check back soon for new organizations.';
                    document.getElementById('error').style.display = 'block';
                    return;
                }
                
                // Show stats
                document.getElementById('club-count').textContent = clubs.length;
                document.getElementById('stats').style.display = 'block';
                
                // Create club cards
                const clubsHtml = clubs.map(club => `
                    <div class="club-card">
                        <div class="club-name">${escapeHtml(club.name)}</div>
                        <div class="club-description">${escapeHtml(club.description)}</div>
                        <button onclick="joinClub('${escapeHtml(club.name)}', this)" class="join-button">
                            Join Now
                            <svg fill="currentColor" viewBox="0 0 20 20">
                                <path fill-rule="evenodd" d="M10.293 3.293a1 1 0 011.414 0l6 6a1 1 0 010 1.414l-6 6a1 1 0 01-1.414-1.414L14.586 11H3a1 1 0 110-2h11.586l-4.293-4.293a1 1 0 010-1.414z" clip-rule="evenodd"></path>
                            </svg>
                        </button>
                    </div>
                `).join('');
                
                document.getElementById('clubs-container').innerHTML = clubsHtml;
                
            } catch (error) {
                console.error('Error loading clubs:', error);
                document.getElementById('loading').style.display = 'none';
                document.getElementById('error').innerHTML = `<strong>Error:</strong> ${error.message}`;
                document.getElementById('error').style.display = 'block';
            }
        }
        
        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }
        
        // Student info management functions
        function saveStudentInfo() {
            const firstName = document.getElementById('firstName').value.trim();
            const lastName = document.getElementById('lastName').value.trim();
            const email = document.getElementById('userEmail').value.trim();
            
            if (firstName && lastName && email && isValidEmail(email)) {
                localStorage.setItem('studentFirstName', firstName);
                localStorage.setItem('studentLastName', lastName);
                localStorage.setItem('studentEmail', email);
                showEmailStatus('Information saved! You can now join clubs instantly.', 'success');
                return true;
            }
            return false;
        }
        
        function loadSavedStudentInfo() {
            const savedFirstName = localStorage.getItem('studentFirstName');
            const savedLastName = localStorage.getItem('studentLastName');
            const savedEmail = localStorage.getItem('studentEmail');
            
            if (savedFirstName) document.getElementById('firstName').value = savedFirstName;
            if (savedLastName) document.getElementById('lastName').value = savedLastName;
            if (savedEmail) {
                document.getElementById('userEmail').value = savedEmail;
                if (savedFirstName && savedLastName) {
                    showEmailStatus('Information loaded from previous session', 'success');
                }
            }
        }
        
        function isValidEmail(email) {
            const emailRegex = /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/;
            return emailRegex.test(email);
        }
        
        function showEmailStatus(message, type) {
            const statusEl = document.getElementById('emailStatus');
            statusEl.textContent = message;
            statusEl.className = `email-status ${type}`;
            
            if (type === 'success') {
                setTimeout(() => {
                    statusEl.style.display = 'none';
                }, 3000);
            }
        }
        
        // Club joining function
        async function joinClub(clubName, buttonElement) {
            const firstName = document.getElementById('firstName').value.trim();
            const lastName = document.getElementById('lastName').value.trim();
            const email = document.getElementById('userEmail').value.trim();
            
            // Check if button is already disabled (already joined)
            if (buttonElement.disabled || buttonElement.classList.contains('joined')) {
                return;
            }
            
            // Validate all fields
            if (!firstName) {
                showEmailStatus('Please enter your first name', 'error');
                document.getElementById('firstName').focus();
                return;
            }
            
            if (!lastName) {
                showEmailStatus('Please enter your last name', 'error');
                document.getElementById('lastName').focus();
                return;
            }
            
            if (!email) {
                showEmailStatus('Please enter your email address', 'error');
                document.getElementById('userEmail').focus();
                return;
            }
            
            if (!isValidEmail(email)) {
                showEmailStatus('Please enter a valid email address', 'error');
                document.getElementById('userEmail').focus();
                return;
            }
            
            // Save student info for future use
            saveStudentInfo();
            
            // Disable button and show loading state
            buttonElement.disabled = true;
            buttonElement.classList.add('joining');
            const originalText = buttonElement.innerHTML;
            buttonElement.innerHTML = 'Joining...';
            
            try {
                showEmailStatus('Adding you to the club roster...', 'success');
                
                const response = await fetch('/join-club', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        first_name: firstName,
                        last_name: lastName,
                        user_email: email,
                        club_name: clubName
                    })
                });
                
                const result = await response.json();
                
                if (response.ok) {
                    // Success animation
                    buttonElement.classList.remove('joining');
                    buttonElement.classList.add('joined');
                    buttonElement.innerHTML = '✓ Joined!';
                    showEmailStatus(result.message, 'success');
                    
                    // Keep the button in "joined" state permanently
                } else {
                    // Reset button on error
                    buttonElement.disabled = false;
                    buttonElement.classList.remove('joining');
                    buttonElement.innerHTML = originalText;
                    showEmailStatus(result.detail || 'Failed to join club', 'error');
                }
                
            } catch (error) {
                console.error('Error joining club:', error);
                // Reset button on error
                buttonElement.disabled = false;
                buttonElement.classList.remove('joining');
                buttonElement.innerHTML = originalText;
                showEmailStatus('Error joining club. Please try again.', 'error');
            }
        }
        
        // Load clubs when page loads
        document.addEventListener('DOMContentLoaded', () => {
            loadClubs();
            loadSavedStudentInfo();
            
            // Save student info when user types
            document.getElementById('firstName').addEventListener('blur', saveStudentInfo);
            document.getElementById('lastName').addEventListener('blur', saveStudentInfo);
            document.getElementById('userEmail').addEventListener('blur', saveStudentInfo);
        });
        

    </script>
</body>
</html>
    """)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)