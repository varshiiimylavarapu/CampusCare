function togglePassword(id, button) {
  const input = document.getElementById(id);
  if (!input) return;
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  if (button) button.setAttribute("aria-label", show ? "Hide password" : "Show password");
}
function openForgot(){document.getElementById("forgotModal").classList.add("show");}
function closeForgot(){document.getElementById("forgotModal").classList.remove("show");}
async function requestOtp(){
  const email=document.getElementById("resetEmail").value.trim();
  const msg=document.getElementById("resetMessage");
  msg.textContent="";
  if(!email){msg.textContent="Enter your registered email.";return;}
  try{
    const data=new FormData();data.append("email",email);
    const res=await fetch("/forgot-password",{method:"POST",body:data});
    const result=await res.json();
    if(!res.ok) throw new Error(result.message);
    document.getElementById("forgotStepOne").classList.add("hidden");
    document.getElementById("otpArea").classList.remove("hidden");
    document.getElementById("otpDemo").innerHTML=`Demo OTP: <strong>${result.otp}</strong><small>Valid for 5 minutes</small>`;
    msg.textContent=result.message;
  }catch(e){msg.textContent=e.message;}
}
async function submitReset(){
 const msg=document.getElementById("resetMessage");
 const data=new FormData();data.append("otp",document.getElementById("resetOtp").value);data.append("new_password",document.getElementById("newPassword").value);
 try{
  const res=await fetch("/reset-password",{method:"POST",body:data});const result=await res.json();
  if(!res.ok)throw new Error(result.message);
  msg.textContent=result.message;msg.className="inline-message success";
  setTimeout(()=>location.reload(),1400);
 }catch(e){msg.textContent=e.message;msg.className="inline-message error";}
}
document.addEventListener("click",e=>{
 const menu=document.querySelector(".profile-menu");
 if(menu && !menu.contains(e.target)) menu.classList.remove("open");
});
document.addEventListener("DOMContentLoaded",()=>{
 const modal=document.getElementById("forgotModal");
 if(modal) modal.addEventListener("click",e=>{if(e.target===modal)closeForgot();});
});
