import { useEffect } from "react";
import { mailHref } from "../AppNav";
import { StudyIcon } from "../StudyIcon";
import { dismissMailNotice, useMailState, watchMail } from "./mailSync";

/** Runs the background mail sync for the signed-in user and tells them about new mail on any page. */
export function MailWatch({ userId }: { userId: string }) {
  useEffect(() => watchMail(userId), [userId]);
  const { notice } = useMailState();
  // The live region stays mounted so screen readers announce the text when it appears.
  return <div className="mail-notice-region" role="status" aria-live="polite">
    {notice && <div className="mail-notice">
      <StudyIcon name="mail" />
      <span className="mail-notice__text">{notice}</span>
      <a className="btn btn-secondary" href={mailHref("inbox")} onClick={dismissMailNotice}>Xem thư</a>
      <button type="button" className="btn btn-quiet" onClick={dismissMailNotice}>Để sau</button>
    </div>}
  </div>;
}
